"""POST /v1/query (JSON) and POST /v1/query/stream (SSE: live steps, then the result)."""
import logging
from collections.abc import Iterator
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, Field

from app.core.config import Settings, get_settings
from app.core.cost import CostMeter
from app.core.limits import Quota, reserve_question
from app.core.security import Identity, current_identity, current_user
from app.core.tracing import graph_config, new_trace_id
from app.memory.trace_owner import remember_owner

log = logging.getLogger(__name__)
router = APIRouter(prefix="/v1", dependencies=[Depends(current_user)])

STEP_LABELS = {
    "input_guard": "Checking the question",
    "remember": "Reading the conversation",
    "cache": "Checking the cache",
    "router": "Choosing the model",
    "pick_tables": "Finding the right tables",
    "generate": "Writing SQL",
    "validate": "Checking the SQL is safe",
    "run": "Running the query",
    "output_guard": "Scanning the result for personal data",
    "save": "Saving to memory",
}
# what the user sees: short and generic, never internal error text (no schema/DB details)
BLOCKED_MESSAGE = "This question was blocked by the safety check."
FAILED_MESSAGE = "I couldn't answer that. Try asking it another way."
SERVER_MESSAGE = "Something went wrong on our side. Please try again."


class QueryRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    conversation_id: UUID | None = None      # UI makes one per chat; None → no memory


def agent_input(body: QueryRequest, identity: Identity) -> dict[str, Any]:
    """Who is asking always comes from the token/key, never from the body.
    user_id = which rows they may see (RLS). person = whose chat memory this is."""
    return {
        "question": body.question,
        "user_id": identity.user_id,
        "person": identity.person if identity.user_id else None,
        "conversation_id": str(body.conversation_id) if body.conversation_id else None,
        "use_cache": True,
    }


def get_graph():
    """Imported here, not at the top: tests swap this function for a fake graph."""
    from app.graph.graph import build_graph
    return build_graph()


def question_quota(body: QueryRequest, identity: Identity = Depends(current_identity),
                   s: Settings = Depends(get_settings)) -> Quota:
    """429 before anything runs. `body` is here on purpose: an invalid question (422) stops first,
    so it never costs the user anything."""
    return reserve_question(identity, s)


def run_config(body: QueryRequest, identity: Identity,
               meter: CostMeter | None = None) -> tuple[str | None, dict[str, Any]]:
    """Langfuse trace for this answer: id chosen up front (for 👍/👎), one chat = one session."""
    trace_id = new_trace_id()
    if trace_id and identity.user_id:
        remember_owner(trace_id, identity.person)       # only this person may rate this answer
    session = str(body.conversation_id) if body.conversation_id else None
    config = graph_config(trace_id, user_id=identity.user_id, session_id=session, tags=["api"])
    if meter:                                       # adds up the cost of every LLM call
        config["callbacks"] = [*config.get("callbacks", []), meter]
    return trace_id, config


def to_response(state: dict[str, Any], trace_id: str | None = None) -> dict[str, Any]:
    """Final agent state → what the client gets."""
    error = state.get("error")
    if error:
        if error.startswith("blocked:"):
            return {"status": "blocked", "message": BLOCKED_MESSAGE, "trace_id": trace_id}
        if error.startswith("off_topic"):
            return {"status": "off_topic", "message": error.split(":", 1)[1].strip(),
                    "trace_id": trace_id}
        return {"status": "failed", "message": FAILED_MESSAGE, "trace_id": trace_id}
    report = state.get("output_report") or {}
    raw, standalone = state.get("raw_question"), state.get("question")
    return {
        "status": "ok",
        "trace_id": trace_id,
        "understood_as": standalone if raw and standalone and standalone != raw else None,
        "cached": bool(state.get("cache_hit")),
        "sql": state.get("sql", ""),
        "columns": state.get("columns", []),
        "rows": jsonable_encoder(state.get("rows", [])),   # Decimal → float, date → ISO text
        "route": state.get("route"),
        "attempts": state.get("attempts", 0),
        "truncated": bool(report.get("truncated")),
        "redactions": report.get("redactions", 0),
    }


@router.post("/query")
def query(body: QueryRequest, identity: Identity = Depends(current_identity),
          quota: Quota = Depends(question_quota)) -> dict:
    trace_id, config = run_config(body, identity, quota.meter)
    try:
        state = get_graph().invoke(agent_input(body, identity), config=config)
    except Exception:
        log.exception("agent failed")
        raise HTTPException(status_code=502, detail=SERVER_MESSAGE)
    finally:
        quota.settle()
    return to_response(state, trace_id)


@router.post("/query/stream", response_class=EventSourceResponse)
def query_stream(body: QueryRequest,
                 identity: Identity = Depends(current_identity),
                 quota: Quota = Depends(question_quota)) -> Iterator[ServerSentEvent]:
    trace_id, config = run_config(body, identity, quota.meter)
    state: dict[str, Any] = {}
    finished = False
    try:
        for mode, chunk in get_graph().stream(
            agent_input(body, identity),
            config=config,
            stream_mode=["updates", "values"],
        ):
            if mode == "values":
                state = chunk                       # latest full state
                continue
            for node, update in chunk.items():      # "updates": one node just finished
                step = {"node": node, "label": STEP_LABELS.get(node, node)}
                if node == "generate" and (update or {}).get("attempts", 1) > 1:
                    step["label"] = f"Fixing the SQL (try {update['attempts']})"
                if node == "cache" and (update or {}).get("cache_hit"):
                    step["label"] = "Found a saved answer"
                yield ServerSentEvent(event="step", data=step)
        finished = True
    except Exception:
        finished = True
        log.exception("agent failed")
        yield ServerSentEvent(event="result", data={"status": "error", "message": SERVER_MESSAGE,
                                                    "trace_id": trace_id})
        return
    finally:
        quota.settle(finished=finished)             # False = the visitor closed the tab
    yield ServerSentEvent(event="result", data=to_response(state, trace_id))
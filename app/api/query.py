"""POST /v1/query (JSON) and POST /v1/query/stream (SSE: live steps, then the result)."""
import logging
from collections.abc import Iterator
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, Field
from app.core.security import current_user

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


def agent_input(body: QueryRequest, user_id: str | None) -> dict[str, Any]:
    """user_id always from the token/key; memory is keyed by user_id + conversation_id."""
    return {
        "question": body.question,
        "user_id": user_id,
        "conversation_id": str(body.conversation_id) if body.conversation_id else None,
        "use_cache": True,
    }


def get_graph():
    """Imported here, not at the top: tests swap this function for a fake graph."""
    from app.graph.graph import build_graph
    return build_graph()


def to_response(state: dict[str, Any]) -> dict[str, Any]:
    """Final agent state → what the client gets."""
    error = state.get("error")
    if error:
        if error.startswith("blocked:"):
            return {"status": "blocked", "message": BLOCKED_MESSAGE}
        if error.startswith("off_topic"):
            return {"status": "off_topic", "message": error.split(":", 1)[1].strip()}
        return {"status": "failed", "message": FAILED_MESSAGE}
    report = state.get("output_report") or {}
    raw, standalone = state.get("raw_question"), state.get("question")
    return {
        "status": "ok",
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
def query(body: QueryRequest, user_id: str | None = Depends(current_user)) -> dict:
    try:
        state = get_graph().invoke(agent_input(body, user_id))
    except Exception:
        log.exception("agent failed")
        raise HTTPException(status_code=502, detail=SERVER_MESSAGE)
    return to_response(state)


@router.post("/query/stream", response_class=EventSourceResponse)
def query_stream(body: QueryRequest,
                 user_id: str | None = Depends(current_user)) -> Iterator[ServerSentEvent]:
    state: dict[str, Any] = {}
    try:
        for mode, chunk in get_graph().stream(
            agent_input(body, user_id),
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
    except Exception:
        log.exception("agent failed")
        yield ServerSentEvent(event="result", data={"status": "error", "message": SERVER_MESSAGE})
        return
    yield ServerSentEvent(event="result", data=to_response(state))
# app/graph/nodes.py
import logging
from functools import lru_cache

from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.core.llm import chat_model
from app.db.audit import log_query, run_logged
from app.db.pool import run_query
from app.graph.guardrails import check_input
from app.graph.joins import connect_tables
from app.graph.output_guard import scan_output
from app.graph.prompt_store import get_prompt
from app.graph.retriever import (
    embed_query, get_examples, retrieve_tables, schema_for_tables, table_cards,
)
from app.graph.router import OFF_TOPIC_MESSAGE, classify, model_for
from app.graph.schema import allowed_tables, get_schema_text
from app.graph.state import AgentState
from app.graph.validator import SQLValidationError, validate_sql
from app.memory.chat_memory import load_history, save_turn
from app.memory.semantic_cache import lookup as cache_lookup, scope_for, store as cache_store

log = logging.getLogger(__name__)

class SQLOutput(BaseModel):
    sql: str = Field(description="A single PostgreSQL SELECT query")


MAX_ATTEMPTS = 3   # 1 first try + 2 retries


@lru_cache
def _llm(model: str):
    """One cached client per model setting (easy: answers directly, hard: thinks first)."""
    return chat_model(model, max_tokens=2000).with_structured_output(SQLOutput)


def generate_sql(state: AgentState) -> dict:
    out = _write_sql(state, state.get("tables"))
    update = {"error": None, "attempts": state.get("attempts", 0) + 1}
    if not out.sql.strip() and state.get("tables"):
        # Empty = "not possible with these tables". Maybe the picker left one out → once more with all.
        everything = sorted(allowed_tables())
        if set(state["tables"]) != set(everything):
            log.warning("empty SQL with tables %s: trying again with all tables", state["tables"])
            out = _write_sql(state, everything)
            update["tables"] = everything
    return {**update, "sql": out.sql}


def _write_sql(state: AgentState, tables: list[str] | None) -> SQLOutput:
    schema = schema_for_tables(tables) if tables else get_schema_text()
    examples = get_examples(state["question"])
    prompt = get_prompt("sql-generator", schema=schema, examples=examples)

    user = f"<question>{state['question']}</question>"
    if state.get("failed_sql") and state.get("error"):          # this is a retry
        user += (
            "\n\nYour previous SQL failed. Fix it and return a corrected query."
            f"\n<previous_sql>{state['failed_sql']}</previous_sql>"
            f"\n<error>{state['error']}</error>"
        )

    model = state.get("model") or get_settings().openai_model
    return _llm(model).invoke(
        [("system", prompt.text), ("human", user)], config=prompt.config)


def validate(state: AgentState) -> dict:
    try:
        safe_sql = validate_sql(state["sql"], allowed_tables())
    except SQLValidationError as e:
        log_query(
            user_id=state.get("user_id", "anonymous"),
            question=state["question"],
            sql=state["sql"],          # the rejected SQL, logged before it is cleared
            status="blocked",
            error=str(e),
        )
        return {"error": str(e), "sql": "", "failed_sql": state["sql"]}
    return {"sql": safe_sql, "error": None}


def run(state: AgentState) -> dict:
    try:
        cols, rows = run_logged(
            state["sql"],
            question=state["question"],
            user_id=state.get("user_id", "anonymous"),
        )
    except Exception as e:             # run_logged already wrote the 'error' row
        return {"error": f"query failed: {e}", "failed_sql": state["sql"]}
    return {"columns": cols, "rows": rows}


class TablePick(BaseModel):
    tables: list[str] = Field(description="Table names needed for the question")


@lru_cache
def _picker():
    return chat_model(get_settings().openai_model, max_tokens=500).with_structured_output(TablePick)


def pick_tables(state: AgentState) -> dict:
    # 1. retrieve: broad candidates from pgvector (recall)
    candidates = retrieve_tables(state["question"])
    # 2. filter: LLM keeps only the tables the question needs (precision)
    prompt = get_prompt("table-picker", cards=table_cards(candidates))
    user = f"<question>{state['question']}</question>"
    out: TablePick = _picker().invoke(
        [("system", prompt.text), ("human", user)], config=prompt.config)
    # 3. safety: only names that were in the candidates
    picked = [t for t in out.tables if t in candidates]
    # 4. bridges: add every middle table needed to join them; fallback = all candidates
    return {"tables": connect_tables(picked) if picked else candidates}

def input_guard(state: AgentState) -> dict:
    reason = check_input(state["question"])
    if reason:
        log_query(
            user_id=state.get("user_id", "anonymous"),
            question=state["question"],
            sql="",
            status="blocked",
            error=f"input guardrail: {reason}",
        )
        return {"error": f"blocked: {reason}"}
    return {"error": None}

def route_question(state: AgentState) -> dict:
    decision = classify(state["question"])
    if decision.route == "off_topic":
        log_query(
            user_id=state.get("user_id", "anonymous"),
            question=state["question"],
            sql="",
            status="off_topic",
            error=f"router: {decision.reason}",
        )
        return {"route": "off_topic", "error": OFF_TOPIC_MESSAGE}
    return {"route": decision.route, "model": model_for(decision.route), "error": None}


def should_retry(state: AgentState) -> bool:
    """Retry only real SQL mistakes, and at most MAX_ATTEMPTS generations in total."""
    return bool(state.get("failed_sql")) and state.get("attempts", 0) < MAX_ATTEMPTS

def output_guard(state: AgentState) -> dict:
    cols, rows, report = scan_output(state.get("columns", []), state.get("rows", []))
    if report["redactions"] or report["dropped_columns"]:
        log_query(
            user_id=state.get("user_id", "anonymous"),
            question=state["question"],
            sql=state.get("sql", ""),
            status="redacted",
            row_count=len(rows),
            error=f"output guardrail: {report}",
        )
    return {"columns": cols, "rows": rows, "output_report": report}

# ---------- chat memory + semantic cache (Redis) ----------

class Standalone(BaseModel):
    question: str = Field(description="The follow-up rewritten as one standalone question")


@lru_cache
def _rewriter():
    return chat_model(get_settings().openai_model, max_tokens=500).with_structured_output(Standalone)


def _history_text(history: list[dict]) -> str:
    return "\n".join(
        f"{i}. Q: {t['question']}\n   SQL: {t['sql']}" for i, t in enumerate(history, 1)
    )


def remember(state: AgentState) -> dict:
    """Follow-up → standalone question, using only THIS person's THIS conversation."""
    raw = state["question"]
    person, conv = state.get("person"), state.get("conversation_id")
    history = load_history(person, conv) if person and conv else []
    if not history:
        return {"raw_question": raw}

    prompt = get_prompt("follow-up-rewriter")
    out: Standalone = _rewriter().invoke([
        ("system", prompt.text),
        ("human", f"<history>\n{_history_text(history)}\n</history>\n<question>{raw}</question>"),
    ], config=prompt.config)
    question = (out.question or "").strip()[:500] or raw
    if question != raw:
        # new text built from several turns → screen it again (split prompt-injection across turns)
        reason = check_input(question)
        if reason:
            log_query(user_id=state.get("user_id", "anonymous"), question=question, sql="",
                      status="blocked", error=f"input guardrail (rewritten follow-up): {reason}")
            return {"raw_question": raw, "error": f"blocked: {reason}"}
    return {"question": question, "raw_question": raw}


def _scope(user_id: str) -> str:
    """The user's allowed states, as RLS sees them right now → cache scope."""
    _, rows = run_query("SELECT auth.my_states()", user_id=user_id)
    return scope_for(rows[0][0] or [])


def cache_check(state: AgentState) -> dict:
    user_id = state.get("user_id")
    if not state.get("use_cache") or not user_id:
        return {"cache_hit": False}
    try:
        scope = _scope(user_id)
        hit = cache_lookup(scope, state["question"], embed_query(state["question"]))
    except Exception:                       # cache problems never break the answer
        log.warning("cache check failed", exc_info=True)
        return {"cache_hit": False}
    if not hit:
        return {"cache_hit": False, "cache_scope": scope}

    a = hit["answer"]
    log_query(user_id=user_id, question=state["question"], sql=a["sql"], status="cached",
              row_count=len(a["rows"]), error=f"similarity {hit['similarity']}")
    return {
        "cache_hit": True, "cache_scope": scope, "error": None, "attempts": 0,
        "sql": a["sql"], "columns": a["columns"], "rows": a["rows"],
        "route": a.get("route"), "output_report": a.get("output_report") or {},
    }


def save(state: AgentState) -> dict:
    """After a successful answer: remember the turn; cache it if it came from the agent."""
    if state.get("error"):
        return {}
    person, conv = state.get("person"), state.get("conversation_id")
    if person and conv:
        save_turn(person, conv, state["question"], state.get("sql", ""))
    if state.get("use_cache") and state.get("cache_scope") and not state.get("cache_hit"):
        try:
            answer = {
                "sql": state.get("sql", ""),
                "columns": state.get("columns", []),
                "rows": jsonable_encoder(state.get("rows", [])),
                "route": state.get("route"),
                "output_report": state.get("output_report") or {},
            }
            cache_store(state["cache_scope"], state["question"], embed_query(state["question"]), answer)
        except Exception:
            log.warning("cache store failed", exc_info=True)
    return {}

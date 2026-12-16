# app/graph/nodes.py
from functools import lru_cache

from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.db.audit import log_query, run_logged
from app.graph.prompts import SYSTEM_PROMPT
from app.graph.schema import get_schema_text, allowed_tables
from app.graph.state import AgentState
from app.graph.validator import SQLValidationError, validate_sql
from app.graph.retriever import get_relevant_schema
from app.graph.prompts import SYSTEM_PROMPT, PICKER_PROMPT
from app.graph.retriever import retrieve_tables, table_cards, schema_for_tables, get_examples
from app.graph.guardrails import check_input

class SQLOutput(BaseModel):
    sql: str = Field(description="A single PostgreSQL SELECT query")


MAX_ATTEMPTS = 3   # 1 first try + 2 retries


@lru_cache
def _llm():
    s = get_settings()
    return ChatOpenAI(
        model=s.openai_model,
        api_key=s.openai_api_key,
        temperature=0,
    ).with_structured_output(SQLOutput)


def generate_sql(state: AgentState) -> dict:
    tables = state.get("tables")
    schema = schema_for_tables(tables) if tables else get_schema_text()
    examples = get_examples(state["question"])
    system = SYSTEM_PROMPT.format(schema=schema, examples=examples)

    user = f"<question>{state['question']}</question>"
    if state.get("failed_sql") and state.get("error"):          # this is a retry
        user += (
            "\n\nYour previous SQL failed. Fix it and return a corrected query."
            f"\n<previous_sql>{state['failed_sql']}</previous_sql>"
            f"\n<error>{state['error']}</error>"
        )

    out: SQLOutput = _llm().invoke([("system", system), ("human", user)])
    return {"sql": out.sql, "error": None, "attempts": state.get("attempts", 0) + 1}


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
    s = get_settings()
    return ChatOpenAI(
        model=s.openai_model, api_key=s.openai_api_key, temperature=0,
    ).with_structured_output(TablePick)


def pick_tables(state: AgentState) -> dict:
    candidates = retrieve_tables(state["question"])
    system = PICKER_PROMPT.format(cards=table_cards(candidates))
    user = f"<question>{state['question']}</question>"
    out: TablePick = _picker().invoke([("system", system), ("human", user)])

    picked = [t for t in out.tables if t in candidates]      # safety: only candidates
    if len(picked) >= 2 and "orders" not in picked and "orders" in candidates:
        picked.append("orders")                               # bridge table
    return {"tables": picked or candidates}                   # fallback: all candidates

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

def should_retry(state: AgentState) -> bool:
    """Retry only real SQL mistakes, and at most MAX_ATTEMPTS generations in total."""
    return bool(state.get("failed_sql")) and state.get("attempts", 0) < MAX_ATTEMPTS
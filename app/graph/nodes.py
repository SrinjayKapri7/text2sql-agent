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
from app.graph.joins import connect_tables
from app.graph.output_guard import scan_output
from app.graph.router import OFF_TOPIC_MESSAGE, classify, model_for

class SQLOutput(BaseModel):
    sql: str = Field(description="A single PostgreSQL SELECT query")


MAX_ATTEMPTS = 3   # 1 first try + 2 retries


@lru_cache
def _llm(model: str):
    """One cached client per model name (cheap model for easy, strong model for hard)."""
    s = get_settings()
    return ChatOpenAI(
        model=model,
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

    model = state.get("model") or get_settings().openai_model
    out: SQLOutput = _llm(model).invoke([("system", system), ("human", user)])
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
    # 1. retrieve: broad candidates from pgvector (recall)
    candidates = retrieve_tables(state["question"])
    # 2. filter: LLM keeps only the tables the question needs (precision)
    system = PICKER_PROMPT.format(cards=table_cards(candidates))
    user = f"<question>{state['question']}</question>"
    out: TablePick = _picker().invoke([("system", system), ("human", user)])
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
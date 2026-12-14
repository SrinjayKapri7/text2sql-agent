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

class SQLOutput(BaseModel):
    sql: str = Field(description="A single PostgreSQL SELECT query")


@lru_cache
def _llm():
    s = get_settings()
    return ChatOpenAI(
        model=s.openai_model,
        api_key=s.openai_api_key,
        temperature=0,
    ).with_structured_output(SQLOutput)


def generate_sql(state: AgentState) -> dict:
    schema = get_relevant_schema(state["question"]) or get_schema_text()   # fallback: full schema
    system = SYSTEM_PROMPT.format(schema=schema)
    user = f"<question>{state['question']}</question>"
    out: SQLOutput = _llm().invoke([("system", system), ("human", user)])
    return {"sql": out.sql, "error": None}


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
        return {"error": str(e), "sql": ""}
    return {"sql": safe_sql, "error": None}


def run(state: AgentState) -> dict:
    try:
        cols, rows = run_logged(
            state["sql"],
            question=state["question"],
            user_id=state.get("user_id", "anonymous"),
        )
    except Exception as e:             # run_logged already wrote the 'error' row
        return {"error": f"query failed: {e}"}
    return {"columns": cols, "rows": rows}
from functools import lru_cache

from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.graph.prompts import SYSTEM_PROMPT
from app.graph.schema import get_schema_text
from app.graph.state import AgentState


class SQLOutput(BaseModel):
    sql: str = Field(description="One PostgreSQL SELECT query, or empty string if not answerable")


@lru_cache
def _llm():
    s = get_settings()
    llm = ChatOpenAI(model=s.openai_model, api_key=s.openai_api_key, temperature=0)
    return llm.with_structured_output(SQLOutput)


def generate_sql(state: AgentState) -> dict:
    messages = [
        ("system", SYSTEM_PROMPT.format(schema=get_schema_text())),
        ("human", f"<question>{state['question']}</question>"),
    ]
    out: SQLOutput = _llm().invoke(messages)
    sql = out.sql.strip().rstrip(";")
    if not sql:
        return {"error": "This question can't be answered from the available data."}
    return {"sql": sql}


from app.graph.schema import allowed_tables
from app.graph.validator import SQLValidationError, validate_sql


def validate(state: AgentState) -> dict:
    if state.get("error"):
        return {}                      # generate already failed → nothing to check
    try:
        return {"sql": validate_sql(state["sql"], allowed_tables())}
    except SQLValidationError as e:
        return {"error": str(e), "sql": ""}
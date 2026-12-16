from typing import Any, TypedDict

class AgentState(TypedDict, total=False):
    question: str
    user_id: str
    sql: str
    error: str | None
    columns: list[str]
    rows: list[tuple[Any, ...]]
    tables: list[str]          # tables chosen by the picker
    attempts: int              # how many times generate ran
    failed_sql: str            # last SQL that failed (shown to the LLM on retry)
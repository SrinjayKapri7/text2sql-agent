from typing import Any, TypedDict

class AgentState(TypedDict, total=False):
    question: str
    user_id: str
    sql: str
    error: str | None
    columns: list[str]
    rows: list[tuple[Any, ...]]
    tables: list[str]          # tables chosen by the picker
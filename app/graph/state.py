from typing import Any, TypedDict

class AgentState(TypedDict, total=False):
    question: str
    user_id: str               # access level: which rows RLS shows (all visitors: 'demo')
    person: str | None         # one email / API key: whose chat memory this is
    sql: str
    error: str | None
    columns: list[str]
    rows: list[tuple[Any, ...]]
    tables: list[str]          # tables chosen by the picker
    attempts: int              # how many times generate ran
    failed_sql: str            # last SQL that failed (shown to the LLM on retry)
    route: str                 # router decision: easy | hard | off_topic
    model: str                 # LLM model chosen for generate_sql
    output_report: dict[str, Any]   # what the output guardrail changed
    raw_question: str          # what the user typed (question = standalone version after memory)
    conversation_id: str | None     # from the UI; None → no chat memory
    use_cache: bool            # True only for API calls (eval / red-team run without the cache)
    cache_hit: bool
    cache_scope: str           # hash of the user's allowed states
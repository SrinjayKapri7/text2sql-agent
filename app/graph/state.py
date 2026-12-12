from typing import TypedDict


class AgentState(TypedDict, total=False):
    """Data passed between LangGraph nodes."""
    question: str   # user's question
    sql: str        # SQL from generate node
    error: str      # set by a node when something fails
from functools import lru_cache

from langgraph.graph import END, START, StateGraph

from app.graph.nodes import generate_sql, validate
from app.graph.state import AgentState


@lru_cache
def build_graph():
    g = StateGraph(AgentState)
    g.add_node("generate", generate_sql)
    g.add_node("validate", validate)
    g.add_edge(START, "generate")
    g.add_edge("generate", "validate")
    g.add_edge("validate", END)        # Sat row: validate → run → END
    return g.compile()
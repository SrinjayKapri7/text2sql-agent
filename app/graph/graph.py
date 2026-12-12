from functools import lru_cache

from langgraph.graph import END, START, StateGraph

from app.graph.nodes import generate_sql
from app.graph.state import AgentState


@lru_cache
def build_graph():
    g = StateGraph(AgentState)
    g.add_node("generate", generate_sql)
    g.add_edge(START, "generate")
    g.add_edge("generate", END)   # step 3: generate → validate → END
    return g.compile()
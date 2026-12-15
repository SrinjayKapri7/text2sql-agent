from functools import lru_cache

from langgraph.graph import END, START, StateGraph

from app.graph.nodes import generate_sql, pick_tables, run, validate
from app.graph.state import AgentState


from functools import lru_cache

from langgraph.graph import END, START, StateGraph

from app.graph.nodes import generate_sql, pick_tables, run, validate
from app.graph.state import AgentState


@lru_cache
def build_graph():
    g = StateGraph(AgentState)
    g.add_node("pick_tables", pick_tables)
    g.add_node("generate", generate_sql)
    g.add_node("validate", validate)
    g.add_node("run", run)

    g.add_edge(START, "pick_tables")
    g.add_edge("pick_tables", "generate")
    g.add_edge("generate", "validate")
    g.add_conditional_edges("validate", lambda s: END if s.get("error") else "run")
    g.add_edge("run", END)
    return g.compile()
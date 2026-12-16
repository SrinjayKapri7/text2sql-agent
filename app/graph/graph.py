from functools import lru_cache

from langgraph.graph import END, START, StateGraph

from app.graph.nodes import (
    generate_sql, input_guard, pick_tables, run, should_retry, validate,
)
from app.graph.state import AgentState


def after_validate(s: AgentState):
    if not s.get("error"):
        return "run"
    return "generate" if should_retry(s) else END


def after_run(s: AgentState):
    if not s.get("error"):
        return END
    return "generate" if should_retry(s) else END


@lru_cache
def build_graph():
    g = StateGraph(AgentState)
    g.add_node("input_guard", input_guard)
    g.add_node("pick_tables", pick_tables)
    g.add_node("generate", generate_sql)
    g.add_node("validate", validate)
    g.add_node("run", run)

    g.add_edge(START, "input_guard")
    g.add_conditional_edges("input_guard", lambda s: END if s.get("error") else "pick_tables")
    g.add_edge("pick_tables", "generate")
    g.add_edge("generate", "validate")
    g.add_conditional_edges("validate", after_validate)
    g.add_conditional_edges("run", after_run)
    return g.compile()
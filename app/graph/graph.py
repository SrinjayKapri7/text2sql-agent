from functools import lru_cache

from langgraph.graph import END, START, StateGraph

from app.graph.nodes import (
    cache_check, generate_sql, input_guard, output_guard, pick_tables, remember, route_question,
    run, save, should_retry, validate,
)
from app.graph.state import AgentState


def after_input_guard(s: AgentState):
    return END if s.get("error") else "remember"


def after_remember(s: AgentState):
    return END if s.get("error") else "cache"


def after_cache(s: AgentState):
    return "save" if s.get("cache_hit") else "router"


def after_router(s: AgentState):
    return END if s.get("route") == "off_topic" else "pick_tables"


def after_validate(s: AgentState):
    if not s.get("error"):
        return "run"
    return "generate" if should_retry(s) else END


def after_run(s: AgentState):
    if not s.get("error"):
        return "output_guard"
    return "generate" if should_retry(s) else END


@lru_cache
def build_graph():
    g = StateGraph(AgentState)
    g.add_node("input_guard", input_guard)
    g.add_node("remember", remember)
    g.add_node("cache", cache_check)
    g.add_node("router", route_question)
    g.add_node("pick_tables", pick_tables)
    g.add_node("generate", generate_sql)
    g.add_node("validate", validate)
    g.add_node("run", run)
    g.add_node("output_guard", output_guard)
    g.add_node("save", save)

    g.add_edge(START, "input_guard")
    g.add_conditional_edges("input_guard", after_input_guard)
    g.add_conditional_edges("remember", after_remember)
    g.add_conditional_edges("cache", after_cache)
    g.add_conditional_edges("router", after_router)
    g.add_edge("pick_tables", "generate")
    g.add_edge("generate", "validate")
    g.add_conditional_edges("validate", after_validate)
    g.add_conditional_edges("run", after_run)
    g.add_edge("output_guard", "save")
    g.add_edge("save", END)
    return g.compile()
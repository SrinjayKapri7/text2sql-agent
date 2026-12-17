"""How the analytics views connect. Used to add missing middle (bridge) tables."""
from collections import deque

JOIN_GRAPH: dict[str, set[str]] = {
    "customers":      {"orders"},
    "orders":         {"customers", "order_items", "order_payments", "order_reviews"},
    "order_items":    {"orders", "products", "sellers"},
    "order_payments": {"orders"},
    "order_reviews":  {"orders"},
    "products":       {"order_items"},
    "sellers":        {"order_items"},
}


def _path(a: str, b: str) -> list[str]:
    """Shortest chain of tables from a to b (breadth-first search). [] if none."""
    prev: dict[str, str | None] = {a: None}
    queue = deque([a])
    while queue:
        cur = queue.popleft()
        if cur == b:
            break
        for nxt in JOIN_GRAPH.get(cur, ()):
            if nxt not in prev:
                prev[nxt] = cur
                queue.append(nxt)
    if b not in prev:
        return []
    path, node = [], b
    while node is not None:
        path.append(node)
        node = prev[node]
    return path


def connect_tables(tables: list[str]) -> list[str]:
    """Add every middle table needed to join all the given tables."""
    result = list(tables)
    for i, a in enumerate(tables):
        for b in tables[i + 1:]:
            for t in _path(a, b):
                if t not in result:
                    result.append(t)
    return result
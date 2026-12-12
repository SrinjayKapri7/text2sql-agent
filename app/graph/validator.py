import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

MAX_LIMIT = 100

_FORBIDDEN_NAMES = ("Insert", "Update", "Delete", "Drop", "Create", "Alter", "AlterTable",
                    "Merge", "Command", "Into", "Copy", "Grant", "TruncateTable")
FORBIDDEN_NODES = tuple(getattr(exp, n) for n in _FORBIDDEN_NAMES if hasattr(exp, n))

BLOCKED_FUNCS = {"dblink", "lo_import", "lo_export", "current_setting", "set_config"}


class SQLValidationError(ValueError):
    pass


def validate_sql(sql: str, allowed: set[str], max_limit: int = MAX_LIMIT) -> str:
    """Return a safe SQL string, or raise SQLValidationError."""
    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except ParseError as e:
        raise SQLValidationError("Could not parse SQL") from e

    if len(statements) != 1:
        raise SQLValidationError("Exactly one statement is allowed")
    tree = statements[0]

    if not isinstance(tree, (exp.Select, exp.Union, exp.Intersect, exp.Except)):
        raise SQLValidationError("Only SELECT queries are allowed")

    for node in tree.walk():
        if isinstance(node, FORBIDDEN_NODES):
            raise SQLValidationError(f"Forbidden operation: {type(node).__name__}")

    cte_names = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    for t in tree.find_all(exp.Table):
        if t.db and t.db.lower() != "analytics":
            raise SQLValidationError(f"Schema not allowed: {t.db}")
        if t.name.lower() not in allowed | cte_names:
            raise SQLValidationError(f"Table not allowed: {t.name}")

    for f in tree.find_all(exp.Func):
        name = (f.name if isinstance(f, exp.Anonymous) else f.sql_name()).lower()
        if name.startswith("pg_") or name in BLOCKED_FUNCS:
            raise SQLValidationError(f"Function not allowed: {name}")

    limit = tree.args.get("limit")
    value = limit.expression if limit else None
    if not (isinstance(value, exp.Literal) and value.is_int and int(value.this) <= max_limit):
        tree = tree.limit(max_limit)

    return tree.sql(dialect="postgres")
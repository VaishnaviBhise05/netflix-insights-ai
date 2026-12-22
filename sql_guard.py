"""Safety checks for AI-generated SQL.

Only a single read-only SELECT (CTEs allowed) on the netflix_titles table passes.
This is one of three layers: (1) this validator, (2) a READ ONLY transaction with a
statement timeout, (3) an optional read-only database user (see README).
"""
import re

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

ALLOWED_TABLE = "netflix_titles"


class UnsafeQueryError(ValueError):
    """Raised when a query is not a safe, read-only SELECT."""


_QUERY_TYPES = (exp.Query,) if hasattr(exp, "Query") else (exp.Select, exp.Union)

_FORBIDDEN_NAMES = (
    "Insert", "Update", "Delete", "Drop", "Create", "Alter", "Command", "Into",
    "Merge", "Set", "TruncateTable", "Grant", "Transaction", "Commit", "Rollback",
)
_FORBIDDEN_NODES = tuple(getattr(exp, n) for n in _FORBIDDEN_NAMES if hasattr(exp, n))

_DANGEROUS_FUNCS = re.compile(
    r"\b(pg_\w+|dblink\w*|lo_\w+|set_config|current_setting|txid_\w+|"
    r"query_to_xml\w*|table_to_xml\w*|cursor_to_xml\w*|database_to_xml\w*|"
    r"schema_to_xml\w*|ts_stat|nextval|setval)\b",
    re.IGNORECASE,
)


def validate_sql(sql: str) -> str:
    """Return the cleaned SQL if it is safe, otherwise raise UnsafeQueryError."""
    cleaned = (sql or "").strip().rstrip(";").strip()
    if not cleaned:
        raise UnsafeQueryError("Empty query.")

    if _DANGEROUS_FUNCS.search(cleaned):
        raise UnsafeQueryError("Query uses a function that is not allowed.")

    try:
        statements = [s for s in sqlglot.parse(cleaned, read="postgres") if s is not None]
    except SqlglotError as exc:
        raise UnsafeQueryError(f"Could not parse the query: {exc}") from exc

    if len(statements) != 1:
        raise UnsafeQueryError("Exactly one SQL statement is allowed.")

    tree = statements[0]
    if not isinstance(tree, _QUERY_TYPES):
        raise UnsafeQueryError("Only SELECT queries are allowed.")

    if _FORBIDDEN_NODES and tree.find(*_FORBIDDEN_NODES):
        raise UnsafeQueryError("Only read-only SELECT queries are allowed.")

    cte_names = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier):
            continue  # table-valued function such as generate_series(); checked by regex above
        if table.db or table.catalog:
            raise UnsafeQueryError("Schema-qualified tables are not allowed.")
        name = table.name.lower()
        if name != ALLOWED_TABLE and name not in cte_names:
            raise UnsafeQueryError(f"Table '{table.name}' is not allowed.")

    return cleaned

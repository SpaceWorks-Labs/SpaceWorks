"""Every SQL function the migrations leave behind, found without a database.

``RunSQL`` is replayed in graph order from its real, already composed SQL. ``RunPython`` is
never run: a function it creates is read from the strings of its own module.
"""
import inspect
import re
import sys

from django.db.migrations.loader import MigrationLoader
from django.db.migrations.operations import RunPython, RunSQL, SeparateDatabaseAndState

STATEMENT = re.compile(
    r"\b(?:(CREATE)\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+(?:public\.)?\"?([a-z_][a-z_0-9]*)\"?\s*\("
    r"|DROP\s+FUNCTION\s+(?:IF\s+EXISTS\s+)?(?:public\.)?\"?([a-z_][a-z_0-9]*)\b(?!\{))",
    re.IGNORECASE)
COMPOSED = re.compile(r"CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+(?:public\.)?\"?[a-z_0-9]*(?:\{|%)", re.IGNORECASE)


def _statements(operation):
    if isinstance(operation, SeparateDatabaseAndState):
        for inner in operation.database_operations:
            yield from _statements(inner)
    elif isinstance(operation, RunSQL):
        rows = operation.sql if isinstance(operation.sql, (list, tuple)) else [operation.sql]
        yield from (row if isinstance(row, str) else row[0] for row in rows)
    elif isinstance(operation, RunPython):
        # The forward code only: its module also holds what the reverse drops.
        source = inspect.getsource(sys.modules[operation.code.__module__])
        yield " ".join(match[0] for match in STATEMENT.finditer(source) if match[1])


def composed_in_python():
    """Migrations whose ``RunPython`` puts a function's name together; the replay cannot read those."""
    return {".".join(key) for key, migration in MigrationLoader(None).graph.nodes.items()
            for operation in migration.operations if isinstance(operation, RunPython)
            and COMPOSED.search(inspect.getsource(sys.modules[operation.code.__module__]))}


def functions_left_by_migrations():
    graph, found, seen = MigrationLoader(None).graph, {}, set()
    for leaf in sorted(graph.leaf_nodes()):
        for key in graph.forwards_plan(leaf):
            if key in seen:
                continue
            seen.add(key)
            for operation in graph.nodes[key].operations:
                for sql in _statements(operation):
                    for match in STATEMENT.finditer(sql):
                        if match[1]:
                            found[match[2].lower()] = ".".join(key)
                        else:
                            found.pop(match[3].lower(), None)
    return found

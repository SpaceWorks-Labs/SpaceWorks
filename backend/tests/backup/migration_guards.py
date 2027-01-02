"""The row triggers the migrations install, read without a database.

Replays the SQL of every migration in order, so a rule about guards can fail in the fast
tests. ``test_space_restore_insert_guards`` asks PostgreSQL the same questions later.
"""
import re
from functools import lru_cache
from unittest import mock

from django.apps import apps
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.operations import RunPython, RunSQL, SeparateDatabaseAndState

FUNCTION = re.compile(
    r"CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+([\w.\"]+)\s*\(.*?AS\s+(\$\w*\$)(.*?)\2", re.S | re.I)
CREATED = re.compile(
    r"CREATE\s+(?:OR\s+REPLACE\s+)?(?:CONSTRAINT\s+)?TRIGGER\s+(\"?\w+\"?)\s+(BEFORE|AFTER|INSTEAD OF)\s+(.*?)\s+"
    r"ON\s+(\"?[\w.]+\"?)\s+.*?EXECUTE\s+(?:FUNCTION|PROCEDURE)\s+([\w.]+)\s*\(", re.S | re.I)
DROPPED = re.compile(r"DROP\s+TRIGGER\s+(?:IF\s+EXISTS\s+)?(\"?\w+\"?)\s+ON\s+(\"?[\w.]+\"?)", re.I)


def _statements(operation):
    if isinstance(operation, SeparateDatabaseAndState):
        for inner in operation.database_operations:
            yield from _statements(inner)
    elif isinstance(operation, RunSQL):
        sql = operation.sql if isinstance(operation.sql, (list, tuple)) else [operation.sql]
        yield from (part if isinstance(part, str) else part[0] for part in sql)
    elif isinstance(operation, RunPython):
        yield from _recorded(operation.code)


def _recorded(code):
    """The SQL a Python step sends. A step that moves data stops at its first query."""
    said = []
    cursor = mock.MagicMock()
    cursor.__enter__.return_value = cursor
    cursor.execute.side_effect = lambda sql, params=None: said.append(str(sql))
    cursor.fetchone.return_value, cursor.fetchall.return_value = None, []
    editor = mock.MagicMock()
    editor.execute.side_effect = lambda sql, params=None: said.append(str(sql))
    editor.connection.vendor, editor.connection.alias = "postgresql", "default"
    editor.connection.cursor.return_value = cursor
    editor.quote_name = editor.connection.ops.quote_name = lambda name: f'"{name}"'
    try:
        code(apps, editor)
    except Exception:  # noqa: BLE001 -- no database here; what was said until then counts
        pass
    return said


@lru_cache(maxsize=1)
def before_insert_guards():
    """{(table, function): body} for every BEFORE INSERT trigger after the last migration."""
    graph = MigrationLoader(None).graph
    bodies, triggers, seen = {}, {}, set()
    for leaf in sorted(graph.leaf_nodes()):
        for key in graph.forwards_plan(leaf):
            if key in seen:
                continue
            seen.add(key)
            for operation in graph.nodes[key].operations:
                for sql in _statements(operation):
                    bodies.update({match[1].strip('"'): match[3] for match in FUNCTION.finditer(sql)})
                    steps = [*DROPPED.finditer(sql), *CREATED.finditer(sql)]
                    for match in sorted(steps, key=lambda found: found.start()):
                        if match.re is DROPPED:
                            triggers.pop((match[2].strip('"'), match[1].strip('"')), None)
                        else:
                            triggers[(match[4].strip('"'), match[1].strip('"'))] = (match[2], match[3], match[5])
    return {(table, function): bodies.get(function, "")
            for (table, _name), (timing, events, function) in triggers.items()
            if timing.upper() == "BEFORE" and "INSERT" in events.upper()}


def tables_read(body):
    return set(re.findall(r"(?:FROM|JOIN)\s+(\w+)", body))

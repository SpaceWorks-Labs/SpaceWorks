"""Did a scheduled cross-space sweep write anything? (decision 2461)

The four sweeps in ``SWEEPS_AUDITED_ON_WRITE`` are audited when a run wrote something; a
run that only read leaves one log line. So the question is answered on the safe side: a
statement is a read only when it is plainly one, and anything not understood counts as
written. Functions are read-only only by name, comments are skipped, every statement of a
script is judged, and a connection opened elsewhere during a run counts as written.
``cursor.callproc``, ``copy_expert`` and drivers used outside Django pass no execute
wrapper: none of the four sweeps uses them, and one that starts to must not be listed.
"""

import logging
import re
import time

from django.db import connections
from django.db.backends.signals import connection_created

from .capabilities import TASK_CAPABILITIES, record_use

logger = logging.getLogger(__name__)
_running = {}

_QUOTED = re.compile(r"""('(?:[^']|'')*'|"(?:[^"]|"")*")|--[^\n]*|/\*.*?\*/""", re.S)
# Scheduler and cache bookkeeping is written by every tick and is not work of the sweep.
_BOOKKEEPING = re.compile(
    r"""\s*(INSERT INTO|UPDATE|DELETE FROM)\s+"?(operations_periodictaskrun|spaceworks_cache)"?[\s(]""")
_READ_STARTS = frozenset({"SELECT", "SET", "SHOW", "SAVEPOINT", "RELEASE", "ROLLBACK", "BEGIN", "COMMIT", "RESET"})
_ROW_LOCK = re.compile(r"\bFOR\s+(NO\s+KEY\s+UPDATE|KEY\s+SHARE|UPDATE|SHARE)\b")
_WRITE_WORDS = re.compile(r"\b(INSERT|UPDATE|DELETE|MERGE|COPY|TRUNCATE|INTO|CALL|ALTER|CREATE|DROP|GRANT|REVOKE)\b")
# What may stand before "(" in a read: SQL syntax, and functions that change no data.
_READ_CALLS = frozenset("""
    ALL AND ANY ARRAY AS BY CASE ELSE EXISTS FILTER FROM HAVING IN JOIN LATERAL NOT ON OR OVER SELECT THEN
    USING VALUES WHEN WHERE DISTINCT UNION EXCEPT INTERSECT
    ABS ARRAY_AGG AVG BOOL_AND BOOL_OR CAST CEIL COALESCE CONCAT COUNT CURRENT_SETTING DATE DATE_TRUNC EXTRACT
    FLOOR GREATEST JSONB_AGG LEAST LENGTH LOWER MAX MIN NOW NULLIF PG_ADVISORY_LOCK PG_ADVISORY_UNLOCK
    PG_ADVISORY_XACT_LOCK PG_TRY_ADVISORY_LOCK PG_TRY_ADVISORY_XACT_LOCK RANK REPLACE ROUND ROW_NUMBER
    SET_CONFIG STRING_AGG SUBSTR SUBSTRING SUM TRIM UPPER
    HAS_SCHEMA_PRIVILEGE HAS_TABLE_PRIVILEGE TO_REGCLASS TO_REGNAMESPACE
""".split())


def may_write(sql):
    if not isinstance(sql, str) or "\\" in sql or "$" in sql:
        return True
    if _BOOKKEEPING.match(sql) and ";" not in sql:
        return False
    text = _QUOTED.sub(lambda found: " X " if found.group(1) else " ", sql).upper()
    for statement in text.split(";"):
        statement = _ROW_LOCK.sub(" ", statement).strip().lstrip("( ")
        if not statement:
            continue
        if statement.split()[0] not in _READ_STARTS or _WRITE_WORDS.search(statement):
            return True
        if any(name not in _READ_CALLS for name in re.findall(r"([A-Z_][A-Z0-9_]*)\s*\(", statement)):
            return True
    return False


class _Watch:
    def __init__(self):
        self.seen, self.started, self.connections = False, time.monotonic(), list(connections.all())

    def __call__(self, execute, sql, params, many, context):
        self.seen = self.seen or may_write(sql)
        return execute(sql, params, many, context)


def _connection_opened(sender, connection, **kwargs):
    for watch in list(_running.values()):
        if connection not in watch.connections:
            watch.seen = True  # a connection nobody watches: in doubt, written


connection_created.connect(_connection_opened, dispatch_uid="tenant_rls_sweep_watch")


def start(task_id):
    watch = _running[task_id] = _Watch()
    for db in watch.connections:
        # First, not appended: the RLS wrapper is appended when a connection opens, and must stay.
        db.execute_wrappers.insert(0, watch)


def finish(task_id, task_name, state):
    watch = _running.pop(task_id, None)
    if watch is None:
        return
    for db in watch.connections:
        if watch in db.execute_wrappers:
            db.execute_wrappers.remove(watch)
    capability = TASK_CAPABILITIES[task_name]
    # A failed run may have read anything before it stopped: it is audited too.
    if watch.seen or state != "SUCCESS":
        record_use(capability, label=task_name, actor_kind="task")
        return
    duration_ms = int((time.monotonic() - watch.started) * 1000)
    logger.info(
        "rls_sweep_nothing_written task=%s capability=%s duration_ms=%s result=nothing written",
        task_name, capability, duration_ms,
        extra={"sweep_task": task_name, "capability": capability, "duration_ms": duration_ms,
               "result": "nothing written"},
    )

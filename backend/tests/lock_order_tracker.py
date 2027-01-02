"""Check PostgreSQL acquisitions against apps.core.lock_order.

We can see explicit KEY SHARE and the known advisory locks inside
pii_assert_mapped_write_allowed. PostgreSQL's implicit FK checks and other
trigger-internal SQL never cross Django's wrapper. The AST guard checks the
source-side parent-lock and write ordering for those paths.
"""

import re
import sys
from contextlib import ExitStack, contextmanager
from hashlib import sha256
from threading import Lock
from unittest.mock import patch

from apps.core.lock_order import (
    AUDIT_SCOPE_LOCK_NAMESPACE, AUDIT_SCOPE_LOCK_RANK, LOCK_SUCCESSORS, PK_ORDERED_TABLES, ROW_LOCK_LEVELS,
)
from django.db import DEFAULT_DB_ALIAS, connections
from django.db.backends.signals import connection_created

LEVELS = {table: level for level, tables in ROW_LOCK_LEVELS.items() for table in tables}
MAKERSPACE = "makerspaces_makerspace"
FOCUSED_LEVELS = {table: LEVELS[table] for table in (
    MAKERSPACE, "events_eventseries", "events_event", "bookings_bookablespace",
)}
MODE = r"NO\s+KEY\s+UPDATE|KEY\s+SHARE|UPDATE|SHARE"
NAME = r'(?:"(?:[^"]|"")+"|[a-z_][a-z_0-9$]*)'
LOCK = re.compile(rf"\bFOR\s+(?P<mode>{MODE})\b(?:\s+OF\s+(?P<targets>(?:{NAME})(?:\s*,\s*(?:{NAME}))*))?", re.IGNORECASE)
INTERESTING = re.compile(
    rf"\bFOR\s+(?:{MODE})\b|\b(?:UPDATE|DELETE|SAVEPOINT|RELEASE|ROLLBACK|ABORT|COMMIT|END|BEGIN|DECLARE)\b|"
    r"\bSTART\s+TRANSACTION\b|\b(?:pg_(?:try_)?advisory_xact_lock|pii_assert_mapped_write_allowed)",
    re.IGNORECASE,
)
QUOTED = r"""'(?:[^']|'')*'|"(?:[^"]|"")*"|(?P<dollar>\$(?:[a-z_]\w*)?\$).*?(?P=dollar)"""
LEXICAL = rf"{QUOTED}|--[^\n]*|/\*.*?\*/"
SQL_TOKEN = re.compile(
    rf"{LEXICAL}|[()]|\b(?:FROM|JOIN|FOR|UPDATE|DELETE|SELECT|WHERE)\b", re.IGNORECASE | re.DOTALL,
)
STATEMENT_TOKEN = re.compile(rf"{LEXICAL}|;", re.IGNORECASE | re.DOTALL)
TABLE_REF = re.compile(
    rf"\s+(?:ONLY\s+)?(?:(?:{NAME})\s*\.\s*)?(?P<table>{NAME})"
    rf"(?:\s+(?:AS\s+)?(?P<alias>(?!(?:JOIN|LEFT|RIGHT|INNER|FULL|CROSS|OUTER|ON|WHERE|"
    rf"ORDER|LIMIT|OFFSET|FOR|GROUP|HAVING|RETURNING|UNION|SET|USING)\b){NAME}))?", re.IGNORECASE,
)
ADVISORY = re.compile(r"^\s*SELECT\s+pg_(try_)?advisory_xact_lock(_shared)?\(", re.IGNORECASE)
CONSTANT_FENCE = re.compile(rf"\s*(73420[123]|{AUDIT_SCOPE_LOCK_NAMESPACE})\s*,\s*(\d+)\s*\)")
MAPPED_ASSERT = re.compile(r"^\s*SELECT\s+pii_assert_mapped_write_allowed\(\s*(%s|\d+|NULL)", re.IGNORECASE)
SAVEPOINT = re.compile(
    rf"^(?P<operation>SAVEPOINT|RELEASE(?:\s+SAVEPOINT)?|ROLLBACK(?:\s+(?:WORK|TRANSACTION))?\s+TO(?:\s+SAVEPOINT)?)"
    rf"\s+(?P<name>{NAME})$", re.IGNORECASE,
)
BEGIN = re.compile(r"^(?:BEGIN\b|START\s+TRANSACTION\b)", re.IGNORECASE)
FINISH = re.compile(r"^(?:COMMIT|END|ROLLBACK|ABORT)\b", re.IGNORECASE)
STORAGE_WRITE = re.compile(r'^UPDATE "makerspaces_makerspace" SET "storage_bytes_used"\s*=')
STRENGTH = {"KEY SHARE": 0, "SHARE": 1, "NO KEY UPDATE": 2, "UPDATE": 3}
MODE_BY_STRENGTH = {strength: mode for mode, strength in STRENGTH.items()}
PII_NAMES = {734201: "global", 734202: "tenant", 734203: "account"}
SETTINGS_KEY = int.from_bytes(sha256(b"messaging-settings").digest()[:8], "big", signed=True)


def _name(identifier):
    return identifier[1:-1].replace('""', '"') if identifier.startswith('"') else identifier.lower()


def _statements(sql):
    start = 0
    for token in STATEMENT_TOKEN.finditer(sql):
        if token[0] == ";":
            yield sql[start:token.start()].strip()
            start = token.end()
    yield sql[start:].strip()


def _without_comments(sql):
    def replace(token):
        value = token[0]
        if value.startswith(("--", "/*")) and value != "/* whatsapp_sender */":
            return " " * len(value)
        return value

    return STATEMENT_TOKEN.sub(replace, sql).strip()


def _row_locks(sql):
    """Resolve OF aliases and keep subquery tables out of an outer bare FOR clause."""
    scopes = [{}]
    for token in SQL_TOKEN.finditer(sql):
        word = token[0].upper()
        if word == "(":
            scopes.append({})
        elif word == ")":
            scopes.pop()
        elif word in {"FROM", "JOIN"}:
            ref = TABLE_REF.match(sql, token.end())
            if ref is not None:
                table = _name(ref["table"])
                alias = _name(ref["alias"]) if ref["alias"] else table
                scopes[-1][alias] = table
        elif word == "FOR":
            lock = LOCK.match(sql, token.start())
            if lock is not None and scopes[-1]:
                targets = lock["targets"]
                aliases = [_name(value.strip()) for value in targets.split(",")] if targets else scopes[-1]
                primary = next(iter(scopes[-1]))
                for alias in aliases:
                    if alias in scopes[-1]:
                        yield (scopes[-1][alias], alias, alias == primary and len(scopes) == 1,
                               STRENGTH[" ".join(lock["mode"].upper().split())], False, len(scopes) > 1)
        elif word in {"UPDATE", "DELETE"}:
            target = token.end()
            if word == "DELETE":
                if not (from_clause := re.match(r"\s+FROM\b", sql[target:], re.IGNORECASE)):
                    continue
                target += from_clause.end()
            if ref := TABLE_REF.match(sql, target):
                table = _name(ref["table"])
                alias = _name(ref["alias"]) if ref["alias"] else table
                # Ordinary UPDATE takes at least NO KEY UPDATE. PostgreSQL can
                # take UPDATE for key-column changes, and DELETE always does.
                mode = "UPDATE" if word == "DELETE" else "NO KEY UPDATE"
                yield table, alias, len(scopes) == 1, STRENGTH[mode], True, len(scopes) > 1


def _primary_keys(sql, params, alias):
    # Preserve offsets into the bind parameters, but ignore predicates from
    # subqueries and literals that cannot constrain this statement's target.
    depth = 0
    where = None
    predicate = list(sql)
    openings = []
    for token in SQL_TOKEN.finditer(sql):
        word = token[0].upper()
        if word == "(":
            openings.append([token.start(), False])
            depth += 1
        elif word == ")":
            start, subquery = openings.pop()
            depth -= 1
            if subquery:
                predicate[start:token.end()] = " " * (token.end() - start)
        elif word == "SELECT" and openings:
            openings[-1][1] = True
        elif word == "WHERE" and depth == 0:
            where = token.end()
        elif word.startswith(("'", "$", "--", "/*")):
            predicate[token.start():token.end()] = " " * len(token[0])
    if where is None:
        return ()
    predicate = "".join(predicate[where:])
    if re.search(r"\b(?:OR|NOT)\b", predicate, re.IGNORECASE):
        return ()  # The ID constraint may apply to only one branch.
    qualifier = rf'(?:"{re.escape(alias)}"|{re.escape(alias)})'
    match = re.search(
        rf'(?:{qualifier}\.|(?<![.\w"]))"?id"?\s*'
        r'(?:=\s*(%s|\d+)|\bIN\s*\(((?:%s|\d+)(?:\s*,\s*(?:%s|\d+))*)\))'
        r'(?=\s*(?:$|\)|AND\b|ORDER\b|LIMIT\b|FOR\b|RETURNING\b))',
        predicate, re.IGNORECASE,
    )
    if match is None:
        return ()
    values = (match[1] or match[2]).split(",")
    start = sql[:where + match.start()].count("%s")
    bind = iter(params[start:])
    keys = tuple(next(bind, None) if token.strip() == "%s" else int(token) for token in values)
    return tuple(dict.fromkeys(keys)) if all(isinstance(key, int) for key in keys) else ()


def _peek(cursor, count):
    """Peek at a client-side result and leave it intact for Django."""
    rows = cursor.fetchmany(count)
    cursor.scroll(0, mode="absolute")
    return rows


def _result_keys(sql, alias, primary, cursor):
    if not primary or getattr(cursor, "name", None) or cursor.rowcount <= 0:
        return ()
    prefix = rf'\s*SELECT\s+(?:DISTINCT\s+)?(?:"?{re.escape(alias)}"?\.)?"?id"?(?:[\s,]|$)'
    if not re.match(prefix, sql, re.IGNORECASE):
        return ()
    return tuple(row[0] for row in _peek(cursor, cursor.rowcount))


class _Transaction:
    def __init__(self, connection, trace):
        self.connection = connection
        self.trace = trace
        self.acquisitions = []
        self.savepoints = []
        self.reset_locks()

    def reset_locks(self):
        self.held = {}
        self.highest = ((-1,), "", [])
        self.names = set()
        self.name_sites = {}
        self.max_pk = {}

    def remember(self, rank, name, keys, strength, site):
        self.acquisitions.append((rank, name, keys, strength, site))
        for key in keys:
            if strength > self.strength(key):
                self.held[key] = strength, site
        self.names.add(name)
        self.name_sites.setdefault(name, site)
        if rank > self.highest[0]:
            self.highest = rank, name, site
        if name in PK_ORDERED_TABLES and keys:
            highest_pk = max(pk for _, pk in keys)
            if name not in self.max_pk or highest_pk > self.max_pk[name][0]:
                self.max_pk[name] = highest_pk, site

    def strength(self, key):
        held = self.held.get(key)
        return held[0] if held is not None else -1

    def savepoint(self, operation, name):
        if operation == "SAVEPOINT":
            self.savepoints.append((name, len(self.acquisitions)))
            return
        for index in range(len(self.savepoints) - 1, -1, -1):
            target, lock_count = self.savepoints[index]
            if target == name:
                break
        else:
            return
        if operation == "RELEASE":
            del self.savepoints[index:]
        else:
            del self.savepoints[index + 1:]
            kept, self.acquisitions = self.acquisitions[:lock_count], []
            self.reset_locks()
            for item in kept:
                self.remember(*item)


def _applying_migration():
    """True while Django's migration executor applies or reverses a migration.

    ``migrate`` runs alone while the site is closed, and one transaction takes its tables in the order
    of its steps (schema changes included), so the order rule for concurrent requests does not apply.
    """
    frame = sys._getframe(1)
    while frame is not None:
        if (frame.f_code.co_name in ("apply_migration", "unapply_migration")
                and frame.f_code.co_filename.replace("\\", "/").endswith("django/db/migrations/executor.py")):
            return True
        frame = frame.f_back
    return False


def _production_site(*, tests=False):
    """Return the last six project frames without loading source lines.

    With ``tests`` a test's own frames count too, so a lock the test took itself is named.
    """
    frames = []
    frame = sys._getframe(1)
    while frame is not None and len(frames) < 6:
        path = frame.f_code.co_filename.replace("\\", "/")
        if ("/apps/" in path and "site-packages" not in path
                and not path.endswith("/apps/tenant_rls/wrapper.py")):
            frames.append(f"{path.split('/apps/', 1)[1]}:{frame.f_lineno}:{frame.f_code.co_name}")
        elif tests and "/tests/" in path and "site-packages" not in path and "/lock_order_" not in path:
            frames.append(f"tests/{path.rsplit('/tests/', 1)[1]}:{frame.f_lineno}:{frame.f_code.co_name}")
        frame = frame.f_back
    return frames[::-1]


class LockOrderTracker:
    def __init__(self, *, focused=False, pii=True, sender_keys=(), extra_levels=None, storage=False,
                 emulate_test_transactions=False):
        self.levels = {**(FOCUSED_LEVELS if focused else LEVELS), **(extra_levels or {})}
        self.focused = focused
        self.pii = pii
        self.storage = storage
        self.senders = {
            int.from_bytes(sha256(f"whatsapp:{key}".encode()).digest()[:8], "big", signed=True)
            for key in sender_keys
        }
        self.transactions = {}
        self.emulate_test_transactions = emulate_test_transactions
        self.base_depths = {}
        self.traces = []
        self.errors = []
        self.sites = []
        self.prior_sites = []

    def _transaction(self, db):
        state = self.transactions.get(db)
        if state is None or state.connection is not db.connection:
            trace = []
            state = self.transactions[db] = _Transaction(db.connection, trace)
        return state

    def _report(self, message, site, prior_site):
        if self.focused:
            raise AssertionError(message)
        self.errors.append(message)
        self.sites.append(site)
        self.prior_sites.append(prior_site)

    def _acquire(self, db, state, rank, name, keys, strength, *, ordered_result=False):
        if keys:
            keys = tuple(key for key in keys if state.strength(key) < strength)
            if not keys:
                return
        site = _production_site(tests=True) if not self.focused else []
        if keys:
            for key in keys:
                if key in state.held and name in self.levels:
                    previous_strength, prior_site = state.held[key]
                    previous_mode = MODE_BY_STRENGTH[previous_strength]
                    self._report(f"{db.alias}: {name} PK {key[1]} lock strength upgrade "
                                 f"from {previous_mode} to {MODE_BY_STRENGTH[strength]}", site, prior_site)
        highest, previous, prior_site = state.highest
        same_level = LOCK_SUCCESSORS.get(name, set()) & state.names
        if highest > rank or same_level:
            if highest <= rank:
                previous = min(same_level)
                prior_site = state.name_sites[previous]
            message = (f"{db.alias}: level {rank[0]} {name} after level {highest[0]} {previous}"
                       f" (recent acquisitions: {state.trace[-12:]})")
            self._report(message, site, prior_site)
        if name in PK_ORDERED_TABLES and keys:
            pks = tuple(pk for _, pk in keys)
            previous_pk, pk_site = state.max_pk.get(name, (None, []))
            if ((previous_pk is not None and min(pks) < previous_pk)
                    or (ordered_result and pks != tuple(sorted(pks)))):
                prior_site = pk_site if previous_pk is not None and min(pks) < previous_pk else site
                self._report(f"{db.alias}: {name} acquired PKs {pks} out of ascending order after {previous_pk}",
                             site, prior_site)
        state.remember(rank, name, keys, strength, site)
        if self.focused and not state.trace:
            self.traces.append(state.trace)
        state.trace.append((rank[0], name))

    def _pii(self, db, state, namespace, pk, strength):
        kind = PII_NAMES[namespace]
        name = "pii_global" if kind == "global" else f"pii_{kind}:{pk}"
        self._acquire(db, state, (0, namespace, pk), name, (name,), strength)

    def _reset_if_idle(self, db):
        # libpq's idle status is independent of Django's reusable Atomic object
        # and of a nested savepoint inside manual transaction control.
        if db.connection is None or db.connection.info.transaction_status == 0:
            self.transactions.pop(db, None)

    def _test_base_depth(self, db, depth):
        # Django marks its TestCase atomics. pytest-django also uses TestCase
        # atomics for rollback-isolated tests, which can open after installation.
        for block in db.atomic_blocks[depth:]:
            if not block._from_testcase:
                break
            depth += 1
        return depth

    def install(self, db, stack):
        if db.vendor != "postgresql":
            return
        if self.emulate_test_transactions:
            # What is open when the autouse guard installs belongs to the harness too: a module-scoped world
            # holds a plain transaction around every test in its file.
            self.base_depths[db] = 0 if self.focused else len(db.atomic_blocks)
        stack.enter_context(db.execute_wrapper(self))

        def boundary(method):
            def run(*args, **kwargs):
                try:
                    return method(*args, **kwargs)
                finally:
                    self._reset_if_idle(db)
            return run

        # Django commits through the driver. In particular, it starts on_commit
        # callbacks after _set_autocommit(True), before set_autocommit() returns.
        for name in ("_commit", "_rollback", "_set_autocommit"):
            method = getattr(db, name, None)
            if callable(method):
                stack.enter_context(patch.object(db, name, boundary(method)))

    def __call__(self, execute, wire_sql, params, many, context):
        db = context["connection"]
        self._reset_if_idle(db)
        base_depth = 0
        if self.emulate_test_transactions:
            # Counted anew for every statement: a harness block that has ended must not hide the next transaction.
            base_depth = self._test_base_depth(db, self.base_depths[db])
        at_test_base = base_depth > 0 and len(db.atomic_blocks) <= base_depth
        if at_test_base:
            # Atomic.__exit__ pops its block before issuing RELEASE or ROLLBACK TO.
            # Only the outer application savepoint reaches the test's baseline.
            self.transactions.pop(db, None)
        sql_text = wire_sql.as_string(db.connection) if hasattr(wire_sql, "as_string") else wire_sql
        if (not isinstance(sql_text, str) or not INTERESTING.search(sql_text)
                or (not self.focused and _applying_migration())):
            return execute(wire_sql, params, many, context)
        cursor = context["cursor"].cursor
        statements = [clean for sql in _statements(sql_text) if (clean := _without_comments(sql))]
        named = getattr(cursor, "name", None)
        for sql in statements:
            if ((named or re.match(r"^DECLARE\b", sql, re.IGNORECASE))
                    and any(table in self.levels for table, *_ in _row_locks(sql))):
                raise AssertionError("Named cursors cannot acquire tracked locks at FETCH time")
        result = execute(wire_sql, params, many, context)
        offset = 0
        values = params if not many and isinstance(params, (list, tuple)) else ()
        for index, sql in enumerate(statements):
            count = sql.count("%s")
            bind = values[offset:offset + count]
            offset += count
            last_result = cursor if index == len(statements) - 1 and not many else None
            self._observe(db, sql, bind, last_result)
        if at_test_base:
            # Base-depth statements, including captured on_commit callback work,
            # run as autocommit would in production.
            self.transactions.pop(db, None)
        else:
            self._reset_if_idle(db)
        return result

    def _observe(self, db, sql, params, cursor):
        if savepoint := SAVEPOINT.match(sql):
            self._transaction(db).savepoint(savepoint["operation"].split()[0].upper(), _name(savepoint["name"]))
            return
        if BEGIN.match(sql):
            self._transaction(db)
            return
        if FINISH.match(sql):
            self.transactions.pop(db, None)
            return
        if not INTERESTING.search(sql):
            return
        if advisory := ADVISORY.match(sql):
            state = self._transaction(db)
            if not params and (literal := CONSTANT_FENCE.match(sql, advisory.end())):
                params = tuple(map(int, literal.groups()))
            if len(params) == 2 and params[0] == AUDIT_SCOPE_LOCK_NAMESPACE:
                if not advisory[1] or cursor is None or _peek(cursor, 1)[0][0]:
                    self._acquire(db, state, AUDIT_SCOPE_LOCK_RANK, "audit_scope",
                                  (("audit_scope", params[1]),), 1)
            elif len(params) == 2 and params[0] in PII_NAMES and self.pii:
                if not advisory[1] or cursor is None or _peek(cursor, 1)[0][0]:
                    self._pii(db, state, *params, int(not advisory[2]))
            elif len(params) == 1 and ("/* whatsapp_sender */" in sql and not self.focused
                                       or params[0] in self.senders):
                self._acquire(db, state, (1,), "whatsapp_sender", (("sender", params[0]),), 1)
            elif tuple(params) == (SETTINGS_KEY,) and not self.focused:
                self._acquire(db, state, (3,), "messaging_settings", ("messaging_settings",), 1)
        elif self.pii and (mapped := MAPPED_ASSERT.match(sql)):
            state = self._transaction(db)
            value = mapped[1]
            tenant = next(iter(params), None) if value == "%s" else None if value.upper() == "NULL" else int(value)
            self._pii(db, state, 734201, 0, 0)
            if tenant is not None:
                self._pii(db, state, 734202, tenant, 0)
        elif self.storage and STORAGE_WRITE.match(sql):
            state = self._transaction(db)
            keys = _primary_keys(sql, params, MAKERSPACE)
            assert keys and all(state.strength((MAKERSPACE, pk)) >= STRENGTH["NO KEY UPDATE"]
                                for pk in keys), sql
        else:
            for table, alias, primary, strength, implicit, nested in _row_locks(sql):
                if table not in self.levels or (not nested and cursor is not None and cursor.rowcount == 0):
                    continue
                state = self._transaction(db)
                result_keys = _result_keys(sql, alias, primary, cursor) if cursor is not None and not implicit else ()
                keys = result_keys or (_primary_keys(sql, params, alias) if primary else ())
                if not nested and cursor is not None and cursor.rowcount != len(keys):
                    keys = ()
                self._acquire(db, state, (self.levels[table],), table,
                              tuple((table, key) for key in keys), strength, ordered_result=bool(result_keys))


def describe(errors, sites, prior_sites):
    """One block per finding, with the call chain of both acquisitions."""
    return "\n".join(dict.fromkeys(
        f"{error}\n  taken at: {' > '.join(site) or 'no project frame'}"
        f"\n  held from: {' > '.join(prior) or 'no project frame'}"
        for error, site, prior in zip(errors, sites, prior_sites)
    ))


@contextmanager
def observe_test_connections(tracker):
    """Install on open PostgreSQL connections and those opened by workers or other aliases."""
    with ExitStack() as stack:
        installed = set()
        mutex = Lock()

        def attach(connection, **kwargs):
            if connection.vendor == "postgresql":
                with mutex:
                    if connection not in installed:
                        tracker.install(connection, stack)
                        installed.add(connection)

        connection_created.connect(attach, weak=False)
        try:
            for db in connections.all(initialized_only=True):
                if db.connection is not None:
                    attach(db)
            yield
        finally:
            connection_created.disconnect(attach)


@contextmanager
def track_lock_order(*, pii=False, sender_keys=(), extra_levels=None, storage=False):
    """Keep focused trace assertions compatible with their selected subset of tables."""
    db = connections[DEFAULT_DB_ALIAS]
    assert db.vendor == "postgresql"
    tracker = LockOrderTracker(focused=True, pii=pii, sender_keys=sender_keys,
                               extra_levels=extra_levels, storage=storage, emulate_test_transactions=True)
    with ExitStack() as stack:
        tracker.install(db, stack)
        yield tracker.traces


def assert_parent_order(traces, *models):
    expected = (MAKERSPACE, *(model._meta.db_table for model in models))
    parent_traces = [trace for trace in traces if any(level == 3 for level, _ in trace)]
    assert parent_traces
    for trace in parent_traces:
        assert tuple(dict.fromkeys(table for _, table in trace)) == expected, trace

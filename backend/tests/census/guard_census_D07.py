"""Detect attempted domain writes even when authentication itself refuses."""
from contextlib import contextmanager
import re

from django.db import connection
import sqlparse
from sqlparse import lexer, tokens as T

from tests.modules.test_switch_matrix_objects_rest_support import _no_write

AUTH_WRITE_EXEMPTIONS = {
    "accounts_devicegrant": "Real native authentication advances only last_used_at on its validated grant.",
    "accounts_deviceactivityday": "Authentication records counts-only native daily activity.",
    "accounts_websessionactivityday": "Authentication records counts-only browser daily activity.",
    "accounts_channelusageday": "Response middleware may flush counts-only channel telemetry.",
}
TARGET = re.compile(r'^\s*(INSERT\s+INTO|UPDATE)\s+"([a-z_]+)"\s+', re.I)
HEARTBEAT = re.compile(
    r'^\s*UPDATE "accounts_devicegrant" SET "last_used_at" = %s '
    r'WHERE "accounts_devicegrant"\."id" = %s\s*$', re.I,
)


def auth_telemetry(sql):
    match = TARGET.match(sql)
    if match is None or match[2] not in AUTH_WRITE_EXEMPTIONS:
        return False
    if match[2] == "accounts_devicegrant":
        return HEARTBEAT.fullmatch(sql) is not None
    # The flat lexer, not sqlparse.parse: parse() groups tokens and refuses a statement over its 10000-token
    # DoS limit (a large multi-row telemetry INSERT), while the lexer has no grouping and no limit.
    if len([part for part in sqlparse.split(sql) if part.strip()]) != 1:
        return False
    # No CTE, secondary mutation, DDL, DELETE or arbitrary database procedure can
    # hide behind an allowed telemetry target. Parameters remain data.
    commands = [value.upper() for ttype, value in lexer.tokenize(sql)
                if ttype in T.Keyword.DML or ttype in T.Keyword.DDL]
    return commands == ["INSERT" if match[1].upper().startswith("INSERT") else "UPDATE"]


AUDIT_WRITE_EXEMPTIONS = {
    "rls.capability_used": "tenant_rls/capabilities.py:record_use audits sampled middleware scope use before admission.",
}
CAPABILITY_INSERT = re.compile(
    r'INSERT INTO "audit_auditlog" \(([^)]+)\) VALUES \((%s(?:, %s)*)\)'
    r'(?: RETURNING "audit_auditlog"\."id")?\s*$', re.I,
)


def capability_audit(sql, params, many, route_name):
    match = CAPABILITY_INSERT.fullmatch(sql)
    if match is None or many or params is None:
        return None
    columns = re.findall(r'"([a-z_]+)"', match[1])
    if len(columns) != len(params) or len(columns) != len(set(columns)):
        return None
    row = dict(zip(columns, params))
    meta = row.get("meta")
    meta = getattr(meta, "adapted", getattr(meta, "obj", meta))
    from apps.tenant_rls.capabilities import ROUTE_CAPABILITIES
    if (row.get("action") != "rls.capability_used" or row.get("actor_id") is not None
            or row.get("makerspace_id") is not None or row.get("target_type") != ""
            or row.get("target_id") != "" or not isinstance(meta, dict)
            or set(meta) != {"capability", "path", "actor_kind"}
            or meta["path"] != route_name
            or ROUTE_CAPABILITIES.get(route_name) != meta["capability"]
            or meta["actor_kind"] not in {"anonymous", "account", "superadmin"}):
        return None
    return meta


# Decision 1503: the hackathon `command()` context creates the EventCommandReceipt BEFORE the command resolves its target, so a
# replay still finds its receipt after the first call deleted or renamed the target. The INSERT is inside the same atomic
# write_boundary, so a foreign or missing target's 404 rolls it back. Exactly these routes, exactly that INSERT; the
# generated-object test proves the rollback (no receipt for the probe operation) and a byte-identical answer in the same case.
# The same hackathon `command()` context (admission_transactions.py:185-211) serves extend-rsvp, move-member and restore.
RECEIPT_FIRST_ROUTES = frozenset({"events-programme-admin-team-delete", "events-programme-admin-team-rename",
                                  "events-programme-admin-applications-extend-rsvp",
                                  "events-programme-admin-team-move-member", "events-programme-admin-team-restore"})


def receipt_first_insert(sql, route_name):
    match = TARGET.match(sql)
    if route_name not in RECEIPT_FIRST_ROUTES or match is None or match[2] != "events_eventcommandreceipt":
        return False
    if not match[1].upper().startswith("INSERT") or len([part for part in sqlparse.split(sql) if part.strip()]) != 1:
        return False
    commands = [value.upper() for ttype, value in lexer.tokenize(sql)
                if ttype in T.Keyword.DML or ttype in T.Keyword.DDL]
    return commands == ["INSERT"]


def domain_audit_count():
    from apps.audit.models import AuditLog
    return AuditLog.objects.exclude(action="rls.capability_used").count()


@contextmanager
def no_domain_writes(*, route_name):
    from apps.audit.models import AuditLog
    attempts, admitted = [], []
    before = set(AuditLog.objects.filter(action="rls.capability_used").values_list("pk", flat=True))

    def guarded(execute, sql, params, many, context):
        if auth_telemetry(sql) or receipt_first_insert(sql, route_name):
            return execute(sql, params, many, context)
        meta = capability_audit(sql, params, many, route_name)
        if meta is not None:
            result = execute(sql, params, many, context)
            admitted.append(meta)
            return result
        try:
            return _no_write(execute, sql, params, many, context)
        except AssertionError:
            attempts.append(sql[:160])
            raise

    # This wrapper covers authentication AND handler SQL. A second blanket
    # wrapper would incorrectly reject the exact telemetry admitted above.
    with connection.execute_wrapper(guarded):
        yield
    assert attempts == [], attempts
    after = list(AuditLog.objects.filter(action="rls.capability_used").exclude(pk__in=before).order_by("pk"))
    assert [row.meta for row in after] == admitted
    assert all(row.actor_id is None and row.makerspace_id is None
               and row.target_type == "" and row.target_id == "" for row in after)

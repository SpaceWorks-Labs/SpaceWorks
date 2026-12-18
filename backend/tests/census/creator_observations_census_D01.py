"""Verified creator attempts shared by the opt-in spy and census cases.

A helper exception is only a candidate. Credit requires an exact HTTP contract and
an unchanged identity/value snapshot around the creator, followed by a passing call.
"""
from contextvars import ContextVar
from uuid import uuid4
from pathlib import Path
import json
import os
import sys

RUN_ID = str(uuid4())
ATTEMPT = ContextVar("creator_quota_attempt", default=None)


def explicit_batch(arguments):
    """The spy may only collect named Python test files, at most ten per run."""
    files = []
    for argument in arguments:
        if argument.startswith("-"):
            continue
        path = Path(argument.split("::", 1)[0])
        assert not path.is_dir(), ("C4 spy requires explicit test FILES, never directories", argument)
        if path.suffix == ".py" and path.name != "spy_creator_joins_census_D01.py":
            assert path.is_file(), ("C4 spy batch file does not exist", argument)
            files.append(str(path))
    assert 1 <= len(files) <= 10, ("C4 spy needs one to ten explicit test files", files)
    return files


def current_test():
    value = os.environ.get("PYTEST_CURRENT_TEST", "")
    return value[:-7] if value.endswith(" (call)") else None


def emit(marker, record):
    sys.__stdout__.write("\n" + marker + "\t" + json.dumps({"run": RUN_ID, **record}, sort_keys=True) + "\n")
    sys.__stdout__.flush()


def typed_refusal(exception, key):
    """Match the decided exception class, status AND payload code for the actual key."""
    from rest_framework.exceptions import ValidationError
    from apps.managed_hosting.extra_quotas import ExtraQuotaReached
    from apps.managed_hosting.space_quotas import CODES, SpaceQuotaReached

    code = str(getattr(exception, "detail", {}).get("code", "")) if isinstance(
        getattr(exception, "detail", None), dict) else ""
    pair = (getattr(exception, "status_code", None), code)
    if type(exception) is ExtraQuotaReached:
        return pair if pair == (409, f"{key}_quota_reached") else None
    if type(exception) is SpaceQuotaReached:
        return pair if pair == (409, CODES.get(key)) and exception.key == key else None
    if type(exception) is ValidationError:
        expected = "upload_limit" if key in {"upload_bytes", "storage"} else "limit_reached"
        return pair if pair in {(400, expected), (400, "plan_limit_reached")} else None
    return None


def snapshot(querysets):
    """Retained row values and identities, including audit, not count-only evidence."""
    return [list(queryset.order_by("pk").values()) for queryset in querysets]


# Exact, reviewed authentication bookkeeping of a native device-grant call: it runs before the view, so
# even a refused request leaves it (apps/accounts/authentication_device.py:68 touches `last_used_at`;
# apps/accounts/device_activity.py inserts the per-day activity row, see support_census_D10). Nothing else
# about the grant, and nothing in any other table, is allowed to change.
GRANT_BOOKKEEPING_COLUMNS = {"accounts.DeviceGrant": ("last_used_at",)}
# accounts.ChannelUsageDay is the same kind of row: per-channel API-call COUNTS (no person, session or path;
# apps/accounts/models_activity.py:39-43) that apps/accounts/channel_usage.py:75-90 flushes from an in-process
# buffer on a timer, so a flush can land inside a refused call on any channel (observed on android).
# accounts.WebSessionActivityDay records browser authentication even when the quota handler refuses.
# channel_activity._record_web_session_day inserts at most one row per session, space and local day.
ACTIVITY_BOOKKEEPING_TABLES = frozenset({
    "accounts.DeviceActivityDay", "accounts.ChannelUsageDay", "accounts.WebSessionActivityDay",
})


def database_snapshot(*, settings_space=None, omit_audit=False):
    """Every domain table, including sidecars and M2M rows, with exact stored values.

    This is deliberately conservative: no transport-table exemption is inferred.
    A newly observed intentional bookkeeping change needs an exact reviewed allowance.
    """
    from django.apps import apps
    from django.db import connection
    statements, result = [], {}
    for model in apps.get_models(include_auto_created=True):
        if (not model._meta.app_config.name.startswith("apps.") or not model._meta.managed
                or model._meta.proxy or model._meta.swapped):
            continue
        if omit_audit and model._meta.app_label == "audit":
            continue
        if model._meta.label in ACTIVITY_BOOKKEEPING_TABLES:
            continue
        table = connection.ops.quote_name(model._meta.db_table)
        row_json = "to_jsonb(t)"
        if settings_space is not None and model._meta.label == "makerspaces.Makerspace":
            row_json = (f"CASE WHEN t.id = {int(settings_space.pk)} THEN "
                        "to_jsonb(t) - 'enabled_modules' - 'enabled_features' - 'updated_at' ELSE to_jsonb(t) END")
        for column in GRANT_BOOKKEEPING_COLUMNS.get(model._meta.label, ()):
            row_json = f"({row_json} - '{column}')"
        statements.append(f"SELECT '{model._meta.label}', COALESCE("
            f"string_agg(({row_json})::text, E'\\n' ORDER BY ({row_json})::text), '') FROM {table} t")
    with connection.cursor() as cursor:
        for start in range(0, len(statements), 80):
            cursor.execute(" UNION ALL ".join(statements[start:start + 80]))
            result.update(cursor.fetchall())
    return result


def quota_attempt(call, *, key, phase, querysets, status, code=None, check=None):
    """Invoke a real creator; publish only candidates inside this exact checked attempt.

    Refusals compare all supplied rows before/after. A last-slot proof additionally
    requires the caller's exact success/effect check. Static completion never infers
    last-slot or race credit from a test's name.
    """
    assert phase in {"refused", "admitted", "last_slot"}
    assert querysets, "declare the creator's domain and audit rows"
    assert "audit.AuditLog" in {queryset.model._meta.label for queryset in querysets}, "audit rows are required"
    assert (phase == "refused") is (code is not None)
    if phase != "refused":
        assert check is not None, "admission needs an exact result/effect witness"
    before, candidates = snapshot(querysets), []
    all_before = database_snapshot() if phase == "refused" else None
    token = ATTEMPT.set(candidates)
    try:
        response = call()
    finally:
        ATTEMPT.reset(token)
    from tests.modules.switch_matrix_object_helpers import response_pair

    assert response_pair(response) == (status, code)
    if phase == "refused":
        assert snapshot(querysets) == before, "quota refusal changed creator or audit rows"
        after = database_snapshot()
        assert after == all_before, ("quota refusal changed domain tables",
            sorted(label for label in after if after[label] != all_before[label]))
    if check:
        check(response)
    nodeid = current_test()
    if nodeid:
        for candidate in candidates:
            if candidate["key"] != key:
                continue
            if phase == "refused" and candidate.get("refusal") != [status, code]:
                continue
            if phase != "refused" and candidate.get("refusal") is not None:
                continue
            emit("CJSPY2", {**candidate, "nodeid": nodeid, "phase": phase,
                            "when": "call",
                            "verified": True, "no_rows": phase == "refused"})
    return response

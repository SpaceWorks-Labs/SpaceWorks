"""Inject the gate change after preflight and before the target row-lock recheck."""

from contextlib import nullcontext
from dataclasses import dataclass
from datetime import timedelta
from typing import Callable

from django.db import connection
from django.urls import resolve
from django.utils import timezone

from apps.core import lock_order
from apps.devices.stop_commands import is_stop
from apps.space_controls.models import SpaceControlState
from apps.space_controls import personal_rights
from apps.tenant_migration.models_source_gate import SourceMigrationGate
from apps.tenant_rls.context import tenant_context
from tests.census.guard_census_D07 import auth_telemetry, capability_audit
from tests.census.inventory_census_D07 import answer
from tests.modules.test_switch_matrix_objects_rest_support import _no_write
from tests.write_admission_census.exempt import (
    CLOSING_RECEIPTS, NO_WRITE, REFUSING_WRITERS, retired_code,
)


STATES = [("open", None), ("read_only", "space_read_only"), ("quiesced", "tenant_migration_quiesced")]
READ_ONLY_EXPORTS = {"data-export-list-create", "data-export-download-url", "finance-event-payout-export"}
# The platform superadmin prepares a person's own copy in a read-only space too (decision 195).
READ_ONLY_PLATFORM = {"platform-member-subject-export-list", "platform-member-subject-export-download"}
# A person's requests about their own data stay open in a read-only space (decision 2362).
READ_ONLY_OWN_DATA = {"member-erasure-request-withdraw", "member-subject-export-list"}
# Staff-role writers answer their own code for a closed space (accounts/staff_account_policy.staff_write).
STAFF_WRITERS = {
    "admin-membership-revoke", "admin-staff-invitation-resend", "admin-staff-invitation-revoke",
    "admin-staff-roles", "admin-staff-roles-detail", "admin-staff-roles-restore", "admin-staff-roles-revoke",
}


HANDLE_ROUTES = {"member-global-profile-handle", "member-profile-handle"}


def permitted_in_read_only(name, body):
    """Exports, a person ending something about themselves (decision 2365) and stopping a machine (2328).

    Clearing a shelf light is a stop. Showing one (`admin-adapter-indicate`) stays refused here.
    """
    if name == "admin-adapter-binding-command":
        return is_stop(body.get("capability"), body.get("command"), body.get("params") or {})
    if name == "admin-shelf-clear":
        return True
    if name in HANDLE_ROUTES:
        return not (body or {}).get("handle")  # giving a handle up ends something; claiming one does not
    return name in READ_ONLY_EXPORTS | READ_ONLY_PLATFORM | READ_ONLY_OWN_DATA or name in personal_rights.ROUTES


@dataclass(frozen=True)
class AdmissionRequest:
    actor: object
    path: str
    body: object
    tenant_id: int
    success_status: int
    send: Callable
    failed_id: int | None = None


def change_state(tenant_id, state):
    now = timezone.now()
    with tenant_context(tenant_id, label="tests.write_admission_race"):
        if state == "read_only":
            SpaceControlState.objects.update_or_create(makerspace_id=tenant_id, defaults={
                "read_only_at": now, "read_only_source": SpaceControlState.ReadOnlySource.MANUAL,
            })
        else:
            SourceMigrationGate.objects.update_or_create(makerspace_id=tenant_id, defaults={
                "state": SourceMigrationGate.State.QUIESCED, "owner_id": SourceMigrationGate.new_owner_id(),
                "heartbeat_at": now, "lease_expires_at": now + timedelta(hours=1),
            })


def still_closed(tenant_id, state):
    with tenant_context(tenant_id, label="tests.write_admission_race"):
        if state == "read_only":
            return SpaceControlState.objects.filter(makerspace_id=tenant_id, read_only_at__isnull=False).exists()
        return SourceMigrationGate.objects.filter(
            makerspace_id=tenant_id, state=SourceMigrationGate.State.QUIESCED).exists()


def writes_only(sql, table):
    """True for a statement whose target is exactly the one table a route is allowed to keep."""
    head = sql.lstrip()
    return bool(table) and any(head.startswith(f'{verb} "{table}"') for verb in ("INSERT INTO", "UPDATE", "DELETE FROM"))


def assert_exempt(request, state, code, name, retired):
    """A retired route answers its code; a route without writes answers as open or refuses. Neither writes."""
    attempts = []

    def no_writes(execute, sql, params, many, context):
        if auth_telemetry(sql) or capability_audit(sql, params, many, name):
            return execute(sql, params, many, context)
        try:
            return _no_write(execute, sql, params, many, context)
        except AssertionError:
            attempts.append(sql[:160])
            raise

    if state != "open":
        change_state(request.tenant_id, state)
    with connection.execute_wrapper(no_writes):
        response = request.send()
    assert not attempts, (request.path, attempts)
    expected = (410, retired) if retired else (request.success_status, None)
    allowed = [expected] + ([(423, code)] if state != "open" else [])  # a closed space may refuse first
    assert answer(response) in allowed, (request.path, response.content)


def assert_refuses(request, state, name):
    """A writer kept only to refuse: no write, open or closed."""
    attempts = []

    def no_writes(execute, sql, params, many, context):
        if auth_telemetry(sql) or capability_audit(sql, params, many, name):
            return execute(sql, params, many, context)
        try:
            return _no_write(execute, sql, params, many, context)
        except AssertionError:
            attempts.append(sql[:160])
            raise

    if state != "open":
        change_state(request.tenant_id, state)
    with connection.execute_wrapper(no_writes):
        response = request.send()
    assert not attempts, (request.path, attempts)
    assert response.status_code in {400, 403, 404, 423}, (request.path, response.content)


def assert_admission(request, state, code, monkeypatch):
    match = resolve(request.path)
    name = match.url_name
    retired = retired_code(match)
    if name in REFUSING_WRITERS:
        assert_refuses(request, state, name)
        return
    if retired or name in NO_WRITE:
        assert_exempt(request, state, code, name, retired)
        return
    expected_success = (request.success_status, None)
    if state == "open":
        response = request.send()
        assert answer(response) == expected_success, (request.path, response.content)
        return

    fired, switching = False, False
    attempts = []
    acquire = lock_order._acquire_rows

    def race(rows, *, writes, **kwargs):
        nonlocal fired, switching
        if request.tenant_id in writes and not switching:
            assert connection.in_atomic_block
            switching = True
            try:
                # A committed closing stays. This one is written on the request's connection, so a savepoint
                # the request rolls back would reopen the space: close it again.
                if not fired or not still_closed(request.tenant_id, state):
                    fired = True
                    change_state(request.tenant_id, state)
            finally:
                switching = False
        return acquire(rows, writes=writes, **kwargs)

    kept = CLOSING_RECEIPTS.get(name)

    def no_domain_writes(execute, sql, params, many, context):
        if switching or auth_telemetry(sql) or capability_audit(sql, params, many, name) or writes_only(sql, kept):
            return execute(sql, params, many, context)
        try:
            return _no_write(execute, sql, params, many, context)
        except AssertionError:
            attempts.append(sql[:160])
            raise

    # These remain usable in read-only mode. They still take a write role and must
    # refuse source quiescence.
    permits_write = state == "read_only" and permitted_in_read_only(name, request.body)
    with monkeypatch.context() as patch:
        patch.setattr(lock_order, "_acquire_rows", race)
        with nullcontext() if permits_write else connection.execute_wrapper(no_domain_writes):
            response = request.send()
    assert not attempts, (request.path, attempts)
    assert fired, (request.path, request.tenant_id, response.status_code, response.content)
    if permits_write:
        assert answer(response) == expected_success, (request.path, response.content)
    elif name in CLOSING_RECEIPTS and answer(response) == expected_success:
        return
    elif name == "admin-staff-roles-bulk-invite":
        assert answer(response) == (409, "bulk_failed"), (request.path, response.content)
        assert response.json()["cause"]["code"] == "tenant_gated", (request.path, response.content)
    elif request.failed_id is None:
        expected = "tenant_gated" if name in STAFF_WRITERS else code
        assert answer(response) == (423, expected), (request.path, response.content)
    else:
        assert answer(response) == (409, "bulk_failed"), (request.path, response.content)
        data = response.json()
        assert (data["failed_id"], data["cause"]["code"]) == (request.failed_id, code)

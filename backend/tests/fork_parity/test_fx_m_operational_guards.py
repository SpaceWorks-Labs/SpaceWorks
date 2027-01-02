from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import StringIO
import json
from queue import Queue
from time import monotonic, sleep
from unittest.mock import Mock
from uuid import uuid4

import pytest
from django.apps import apps
from django.core.management import CommandError, call_command
from django.db import connection, transaction
from django.db.migrations.state import ProjectState
from django.db.models.signals import pre_migrate
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.backup.models import DeploymentRecoveryState
from apps.boxes.models import QrCode
from apps.core.lock_order import lock_makerspace
from apps.makerspaces.models import Makerspace
from apps.operations.models import QrPrintBatch, QrPrintBatchItem, StocktakeLine, StocktakeSession
from apps.tenant_migration.models import TenantDumpCapture
from tests.return_helpers import authenticated_client, make_member, make_product, make_space


def _change_module_after_view_check(monkeypatch, views, space, key):
    original = views.require_module

    def require_module(candidate, module):
        result = original(candidate, module)
        if result.pk == space.pk and module == key:
            lock_makerspace(space.pk, role="lock_only")  # the key fence first: this switch shares the request's transaction
            Makerspace.objects.filter(pk=space.pk).update(
                enabled_modules=[name for name in space.enabled_modules if name != key],
            )
        return result

    monkeypatch.setattr(views, "require_module", require_module)


@pytest.mark.django_db
@pytest.mark.allow_unadmitted_write(reason="The test itself switches the module off inside the request.")
@pytest.mark.parametrize("add_item", [False, True])
def test_p1_9_qr_mutation_rechecks_module_under_lock(monkeypatch, add_item):
    from apps.operations import views_qr_batches

    space = make_space("fxm-batch-module")
    staff = make_member("fxm-batch-actor", space)
    client = authenticated_client(staff)
    batch = QrPrintBatch.objects.create(makerspace=space, title="Existing")
    target = make_product(space)
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=target.pk)
    _change_module_after_view_check(monkeypatch, views_qr_batches, space, "qr_print_batches")
    if add_item:
        response = client.post(reverse("qr-print-batch-items", args=[batch.pk]), {"qr_code_id": qr.pk}, format="json")
    else:
        response = client.post(reverse("qr-print-batches", args=[space.pk]), {"title": "New"}, format="json")
    assert (response.status_code, response.data["code"]) == (404, "module_disabled")
    assert QrPrintBatch.objects.filter(makerspace=space).count() == 1
    assert not QrPrintBatchItem.objects.filter(batch=batch).exists()


@pytest.mark.django_db
@pytest.mark.allow_unadmitted_write(reason="The test itself switches the module off inside the request.")
@pytest.mark.parametrize(("route", "initial"), [
    ("stocktakes", None), ("stocktake-count-lines", "counting"), ("stocktake-complete", "counting"),
    ("stocktake-approve", "completed"), ("stocktake-apply-adjustments", "approved"),
])
def test_p1_10_stocktake_mutation_rechecks_module_under_lock(monkeypatch, route, initial):
    from apps.operations import views_stocktake

    space = make_space("fxm-stocktake-module")
    staff = make_member("fxm-stocktake-actor", space)
    client = authenticated_client(staff)
    item = make_product(space)
    session = None
    payload = {}
    if initial:
        session = StocktakeSession.objects.create(makerspace=space, status=initial)
    if route == "stocktake-count-lines":
        payload = {"product_id": item.pk, "counted_quantity": 3}
    _change_module_after_view_check(monkeypatch, views_stocktake, space, "stocktake")
    response = client.post(reverse(route, args=[session.pk if session else space.pk]), payload, format="json")
    assert (response.status_code, response.data["code"]) == (404, "module_disabled")
    assert not StocktakeLine.objects.filter(stocktake__makerspace=space).exists()
    if session:
        session.refresh_from_db()
        assert session.status == initial
    else:
        assert not StocktakeSession.objects.filter(makerspace=space).exists()


@pytest.mark.django_db
def test_p1_11_asset_generation_service_rechecks_the_disabled_module():
    from apps.inventory.models import InventoryAsset, TrackingMode
    from apps.makerspaces.guards import SurfaceOff
    from apps.operations.services_qr_assets import generate_assets_with_qr

    space = make_space("fxm-asset-units-off")
    staff = make_member("fxm-asset-units-actor", space)
    item = make_product(space, tracking_mode=TrackingMode.INDIVIDUAL, total_quantity=0, available_quantity=0)
    Makerspace.objects.filter(pk=space.pk).update(
        enabled_modules=[name for name in space.enabled_modules if name != "asset_units"],
    )
    with pytest.raises(SurfaceOff) as refusal:
        generate_assets_with_qr(staff, item, {"count": 2, "add_units": True})
    assert (refusal.value.status_code, refusal.value.detail["code"]) == (404, "module_disabled")
    assert not InventoryAsset.objects.filter(product=item).exists()
    assert not QrCode.objects.filter(makerspace=space).exists()

@pytest.mark.django_db
def test_p2_4_batch_audit_failure_rolls_back_created_batch(monkeypatch):
    space = make_space("fxm-batch-audit")
    client = authenticated_client(make_member("fxm-batch-audit-staff", space))
    original = audit.record

    def write_then_fail(actor, action, **kwargs):
        event = original(actor, action, **kwargs)
        if action == "qr_print_batch.created":
            raise RuntimeError("audit persistence failed")
        return event

    monkeypatch.setattr(audit, "record", write_then_fail)
    with pytest.raises(RuntimeError, match="audit persistence failed"):
        client.post(reverse("qr-print-batches", args=[space.pk]), {"title": "Rollback"}, format="json")
    assert not QrPrintBatch.objects.filter(makerspace=space).exists()
    assert not AuditLog.objects.filter(makerspace=space, action="qr_print_batch.created").exists()


@pytest.mark.django_db
@pytest.mark.parametrize("control", [False, True])
def test_p2_6_print_transition_uses_locked_module_guard(control):
    from django.contrib import messages
    from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
    from django.contrib.messages import get_messages
    from django.test import Client
    from apps.makerspaces.guards import SurfaceOff
    from apps.operations.services_qr_assets import mark_batch_printed
    from tests.accounts.reauth_helpers import force_recent_control_login

    space = make_space("fxm-qr-print-off")
    batch = QrPrintBatch.objects.create(makerspace=space, title="No print")
    Makerspace.objects.filter(pk=space.pk).update(
        enabled_modules=[name for name in space.enabled_modules if name != "qr_print_batches"],
    )
    if control:
        client = Client()
        force_recent_control_login(client, User.objects.create_superuser(username="fxm-qr-print-root"))
        response = client.post(reverse("admin:operations_qrprintbatch_changelist"), {
            "action": "mark_printed_selected", ACTION_CHECKBOX_NAME: str(batch.pk), "index": "0",
        })
        assert response.status_code == 302
        assert [(notice.level, str(notice)) for notice in get_messages(response.wsgi_request)] == [
            (messages.ERROR, f"{batch.pk}: qr_print_batches is turned off for this makerspace."),
        ]
    else:
        staff = make_member("fxm-qr-print-actor", space)
        with pytest.raises(SurfaceOff) as refused:
            mark_batch_printed(staff, batch)
        assert (refused.value.status_code, refused.value.detail["code"]) == (404, "module_disabled")
    batch.refresh_from_db()
    assert (batch.status, batch.printed_at) == (QrPrintBatch.Status.DRAFT, None)
    assert not AuditLog.objects.filter(action="qr_print_batch.printed", makerspace=space).exists()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("disable_first", [True, False])
def test_p2_7_print_and_module_disable_serialize_on_makerspace_row(disable_first):
    from django.db import close_old_connections, connections
    from apps.makerspaces.guards import SurfaceOff
    from apps.makerspaces.module_install import uninstall_module
    from apps.operations.services_qr_assets import mark_batch_printed

    space = make_space("fxm-print-toggle-race")
    batch = QrPrintBatch.objects.create(makerspace=space, title="Race")
    actor = User.objects.create_superuser(username="fxm-print-toggle-root")
    competitor = Queue()

    def first():
        if disable_first:
            uninstall_module(space, "qr_print_batches", actor=actor)
        else:
            mark_batch_printed(actor, batch)

    def second():
        close_old_connections()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '10s'")
                cursor.execute("SELECT pg_backend_pid()")
                competitor.put(cursor.fetchone()[0])
            if disable_first:
                try:
                    mark_batch_printed(actor, batch)
                except SurfaceOff as exc:
                    return exc.status_code, exc.detail["code"]
                return None
            return uninstall_module(space, "qr_print_batches", actor=actor)
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            first()
            followup = pool.submit(second)
            pid = competitor.get(timeout=5)
            deadline = monotonic() + 5
            blocked = False
            while not blocked and monotonic() < deadline:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid() = ANY(pg_blocking_pids(%s))", [pid])
                    blocked = cursor.fetchone()[0]
                if not blocked:
                    sleep(0.02)
            assert blocked, "the two mutations did not serialize on the makerspace"
        expected = (404, "module_disabled") if disable_first else ["qr_print_batches"]
        assert followup.result(timeout=10) == expected
    batch.refresh_from_db()
    assert batch.status == (QrPrintBatch.Status.DRAFT if disable_first else QrPrintBatch.Status.PRINTED)
    assert AuditLog.objects.filter(action="qr_print_batch.printed", makerspace=space).count() == int(not disable_first)


@pytest.mark.django_db
def test_p2_9_throttle_counts_proxied_but_not_direct_loopback_probes(monkeypatch):
    from apps.operations.views_health import ReadinessThrottle

    monkeypatch.setattr(ReadinessThrottle, "THROTTLE_RATES", {"readiness": "2/min"})
    monkeypatch.setattr("apps.backup.host_readiness.assert_host_ready", Mock())
    monkeypatch.setattr("apps.encryption.readiness.assert_ready", Mock())
    client = APIClient()
    url = reverse("readiness")
    for _ in range(2):
        assert client.get(url, HTTP_X_FORWARDED_FOR="203.0.113.72").status_code == 200
    throttled = client.get(url, HTTP_X_FORWARDED_FOR="203.0.113.72")
    assert (throttled.status_code, throttled.data["code"]) == (429, "throttled")
    assert [client.get(url).status_code for _ in range(4)] == [200, 200, 200, 200]


@pytest.mark.django_db
@pytest.mark.parametrize("state", ["archived", "importing", "source_closed", "recovery_closed", "recovery_missing"])
def test_ps09_recompute_rechecks_admission_before_storage_reads(monkeypatch, state):
    from apps.inventory import public_image_storage
    from apps.makerspaces.management.commands.recompute_storage import Command
    from apps.tenant_migration.models_source_gate import SourceMigrationGate

    space = make_space("fxm-recompute-admission")
    space.logo_key, space.storage_bytes_used = "makerspace/1/logo.png", 321
    space.save(update_fields=["logo_key", "storage_bytes_used"])
    now = timezone.now()
    if state == "archived":
        Makerspace.objects.filter(pk=space.pk).update(archived_at=now)
    elif state == "importing":
        Makerspace.objects.filter(pk=space.pk).update(lifecycle_state="importing")
    elif state == "source_closed":
        SourceMigrationGate.objects.create(
            makerspace=space, state=SourceMigrationGate.State.QUIESCED, owner_id=uuid4(),
            heartbeat_at=now, lease_expires_at=now + timedelta(hours=1),
        )
    elif state == "recovery_closed":
        DeploymentRecoveryState.objects.filter(pk=1).update(mode=DeploymentRecoveryState.Mode.QUIESCED)
    else:
        DeploymentRecoveryState.objects.filter(pk=1).delete()
    head = Mock(return_value=3)
    monkeypatch.setattr(public_image_storage, "object_size", head)
    output = StringIO()
    assert Command(stdout=output)._recompute(space) is False
    space.refresh_from_db()
    assert space.storage_bytes_used == 321
    head.assert_not_called()
    assert "total=" not in output.getvalue()


@pytest.mark.django_db(transaction=True)
def test_b4_storage_reconciliation_skips_frozen_space_but_reconciles_others():
    from apps.tenant_migration.models_source_gate import SourceMigrationGate

    frozen = make_space("fxm-recompute-frozen")
    other = make_space("fxm-recompute-other")
    Makerspace.objects.filter(pk__in=[frozen.pk, other.pk]).update(storage_bytes_used=321)
    now = timezone.now()
    SourceMigrationGate.objects.create(
        makerspace=frozen, state=SourceMigrationGate.State.QUIESCED, owner_id=uuid4(),
        heartbeat_at=now, lease_expires_at=now + timedelta(hours=1),
    )
    output = StringIO()
    with pytest.raises(CommandError, match="Storage recompute incomplete"):
        call_command("recompute_storage", stdout=output)
    frozen.refresh_from_db()
    other.refresh_from_db()
    assert (frozen.storage_bytes_used, other.storage_bytes_used) == (321, 0)
    assert f"{frozen.slug}: reconciliation refused" in output.getvalue()
    assert f"{other.slug}: total=0 bytes" in output.getvalue()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("fail_audit", [False, True])
def test_ps13_ps14_recompute_audit_and_success_output_follow_counter_commit(monkeypatch, fail_audit):
    from apps.inventory import public_image_storage

    space = make_space("fxm-recompute-audit")
    space.logo_key, space.storage_bytes_used = "makerspace/1/logo.png", 321
    space.save(update_fields=["logo_key", "storage_bytes_used"])
    monkeypatch.setattr(public_image_storage, "object_size", Mock(return_value=7))
    output = StringIO()
    original = audit.record

    def check(actor, action, **kwargs):
        if action == "makerspace.storage_recomputed":
            assert "total=" not in output.getvalue()
            if fail_audit:
                raise RuntimeError("audit unavailable")
        return original(actor, action, **kwargs)

    monkeypatch.setattr(audit, "record", check)
    if fail_audit:
        with pytest.raises(RuntimeError, match="audit unavailable"):
            call_command("recompute_storage", space.slug, stdout=output)
        space.refresh_from_db()
        assert space.storage_bytes_used == 321 and "total=" not in output.getvalue()
    else:
        call_command("recompute_storage", space.slug, stdout=output)
        event = AuditLog.objects.get(makerspace=space, action="makerspace.storage_recomputed")
        assert (event.actor_id, event.meta["before"], event.meta["after"]) == (
            None, {"storage_bytes_used": 321}, {"storage_bytes_used": 7},
        )
        assert event.meta["breakdown"]["public_images"] == 7
        assert "total=7 bytes" in output.getvalue()


@pytest.mark.django_db
def test_p2_14_recompute_refuses_unknown_operator_before_counter_change():
    space = make_space("fxm-recompute-unknown")
    Makerspace.objects.filter(pk=space.pk).update(storage_bytes_used=321)
    with pytest.raises(CommandError, match="active platform superadmin"):
        call_command("recompute_storage", space.slug, actor="missing-operator", stdout=StringIO())
    space.refresh_from_db()
    assert space.storage_bytes_used == 321
    assert not AuditLog.objects.filter(makerspace=space, action="makerspace.storage_recomputed").exists()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("fault", ["sql", "recovery_changed", "lost_commit_ack"])
def test_ps14_recompute_failure_never_reports_a_committed_total(monkeypatch, fault):
    from django.db import OperationalError
    from apps.inventory import public_image_storage

    space = make_space("fxm-recompute-sql-error")
    space.logo_key, space.storage_bytes_used = "makerspace/1/logo.png", 321
    space.save(update_fields=["logo_key", "storage_bytes_used"])
    monkeypatch.setattr(public_image_storage, "object_size", Mock(return_value=7))
    output = StringIO()
    original_commit = connection.commit

    def lost_ack():
        original_commit()
        raise OperationalError("commit acknowledgement lost")

    def inject(execute, sql, params, many, context):
        if sql.startswith('UPDATE "makerspaces_makerspace"') and "storage_bytes_used" in sql:
            if fault == "sql":
                execute("SELECT 1 / 0", None, False, context)
            elif fault == "recovery_changed":
                DeploymentRecoveryState.objects.filter(pk=1).update(mode=DeploymentRecoveryState.Mode.QUIESCED)
        return execute(sql, params, many, context)

    with monkeypatch.context() as patch:
        if fault == "lost_commit_ack":
            patch.setattr(connection, "commit", lost_ack)
        expected = "Storage recompute incomplete" if fault == "recovery_changed" else "outcome uncertain"
        with connection.execute_wrapper(inject), pytest.raises(CommandError, match=expected):
            call_command("recompute_storage", space.slug, stdout=output)
    space.refresh_from_db()
    assert space.storage_bytes_used == (7 if fault == "lost_commit_ack" else 321)
    assert "total=" not in output.getvalue()


@pytest.mark.django_db(transaction=True)
def test_b6_nested_tenant_boundary_holds_its_lock_until_outer_commit(monkeypatch):
    from apps.tenant_migration import gate_locks
    from apps.tenant_migration.gate_runtime import boundary_tenant_write

    space = make_space("fxm-gate-retained")
    other = connection.copy()
    monkeypatch.setattr(gate_locks, "_new_lock_connection", Mock(side_effect=AssertionError("used a separate backend")))

    def can_lock():
        with other.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_xact_lock(%s, %s)", [gate_locks.SOURCE_GATE_LOCK_NAMESPACE, space.pk])
            return cursor.fetchone()[0]

    try:
        with transaction.atomic():
            with boundary_tenant_write(space.pk), transaction.atomic(), boundary_tenant_write(space.pk):
                pass
            assert can_lock() is False
        assert can_lock() is True
    finally:
        other.close()


@pytest.mark.django_db
def test_b7_upgrade_and_claims_refuse_unfinished_legacy_captures():
    from apps.tenant_migration.tenant_dump_capture import _claim_capture
    from apps.tenant_migration.tenant_dump_catalog import CATALOG_SCHEMA_SHA256
    from apps.tenant_migration.tenant_dump_derivation import _claim_derivation
    from apps.tenant_migration.tenant_dump_errors import TenantDumpBuildError, TenantDumpVerificationError

    actor = User.objects.create_superuser(username="fxm-capture-operator")
    common = {"requested_by": actor, "source_makerspace_id": 1, "source_makerspace_slug": "fxm-upgrade",
              "source_encryption_mode": False}
    legacy = TenantDumpCapture.objects.create(**common, catalog_digest="a" * 64)
    captured = TenantDumpCapture.objects.create(**common, catalog_digest="a" * 64, status=TenantDumpCapture.Status.CAPTURED)
    current = TenantDumpCapture.objects.create(**common, catalog_digest=CATALOG_SCHEMA_SHA256)
    terminal = TenantDumpCapture.objects.create(
        **common, catalog_digest="a" * 64, status=TenantDumpCapture.Status.PENDING_PUBLICATION,
    )
    sender = apps.get_app_config("tenant_migration")
    for plan in ([], [(object(), False)]):
        with pytest.raises(CommandError, match="Pause new tenant dump capture requests") as refusal:
            pre_migrate.send(sender=sender, apps=apps, using="default", plan=plan)
        assert str(legacy.pk) in str(refusal.value) and str(captured.pk) in str(refusal.value)
        assert str(current.pk) not in str(refusal.value) and str(terminal.pk) not in str(refusal.value)
    pre_migrate.send(sender=sender, apps=apps, using="default", plan=[(object(), True)])
    pre_migrate.send(sender=sender, apps=ProjectState().apps, using="default", plan=[(object(), False)])
    with pytest.raises(TenantDumpBuildError, match="release that started them"):
        _claim_capture(legacy.pk)
    with pytest.raises(TenantDumpVerificationError, match="release that started them"):
        _claim_derivation(captured.pk)
    legacy.refresh_from_db()
    captured.refresh_from_db()
    assert (legacy.status, captured.status) == (TenantDumpCapture.Status.REQUESTED, TenantDumpCapture.Status.CAPTURED)


@pytest.mark.django_db(transaction=True)
def test_telemetry_drain_retries_detached_bucket_after_rollback():
    from apps.apiclients import telemetry
    from apps.apiclients.models import ApiClient
    from tests.test_apiclient_usage_telemetry import FakeRedis

    space = make_space("fxm-telemetry-rollback")
    client, _ = ApiClient.issue(
        label="Usage test", makerspace=space, scopes=["public:read"], client_type="server",
        allowed_origins=["https://usage.example.test"],
    )
    at = timezone.now().replace(second=1, microsecond=0)
    closed = at + timedelta(minutes=1)
    key = telemetry.bucket_key("signed", at)
    cache = FakeRedis()
    cache.hashes[key] = {client.client_id: json.dumps({"timestamp": at.isoformat(), "resolved_ip": "192.0.2.9"})}
    with pytest.raises(RuntimeError, match="force rollback"):
        with transaction.atomic():
            assert telemetry.flush_usage_observations(now=closed, redis_client=cache) == 1
            raise RuntimeError("force rollback")
    drained, = cache.hashes
    assert drained.startswith(key + ":draining:")
    client.refresh_from_db()
    assert client.last_seen_at is None
    assert telemetry.flush_usage_observations(now=closed, redis_client=cache) == 1
    client.refresh_from_db()
    assert (client.last_seen_at, client.last_seen_ip, cache.hashes) == (at, "192.0.2.9", {})

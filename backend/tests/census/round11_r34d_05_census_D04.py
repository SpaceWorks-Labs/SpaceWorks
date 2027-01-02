"""Round 34 lane D shard 05 (decisions 627, 760, 1016): managed backup staging / capture / locks, restore decision window, artifact promotion and retained event pages (persisted worlds of the backup and cloud suites).

* ``managed.staging.store``  a staged ciphertext expires 7 ELAPSED days after the call instant unless the caller names an expiry (storage, capability probe and quota reservation are named stand-ins; the digest/size checks run for real)
* ``backup_control.Command._diff_wait.wait_for_decision``  the decision deadline is ``now + BACKUP_DECISION_SECONDS``; an undecided restore is polled while ``now < deadline`` (strict) and aborted AT the deadline, stamping the abort at that instant; a decision that
  landed wins
* ``promotion._promote_atomic``  a promoted archive with no expiry is completed and promoted at the call instant and expires ``retention_days`` ELAPSED days later (the ledger and its components carry the same instant)
* ``managed.operation_lock.managed_operation_lock``  a blocking contender keeps polling until ``monotonic() >= start + timeout`` (a fake monotonic clock that only ``sleep`` advances: exactly ``timeout / 0.05`` polls), a non-blocking one refuses at once
* ``managed.capture.capture_pause``  the drain loop sleeps ``min(1, remaining)`` while ``now < drain_until`` (strict: one microsecond before the end it sleeps 1 us more) and the capture body starts exactly at ``drain_until``
* ``event_page_verification.verify_event_pages``  a working session must lie inside the owner (event) window: starting at the window start / ending at its end passes, one microsecond outside either end is refused (Event owner: stored instants; series owner: the local ``dtstart`` wall time in ``recurrence_timezone``, i.e. New York local midnight of the scenario day, checked against the zoneinfo oracle)
"""
import hashlib
import tempfile
import uuid
from datetime import datetime, time, timedelta
from fractions import Fraction
from io import BytesIO, StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from tests.census.ad_common_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

DAYS = 7


def store(case, patch):
    from django.conf import settings
    from apps.backup.managed import staging
    from apps.backup.managed.models_staging import ManagedStagedObject
    at = case.now
    freeze(patch, at)
    payload = b"cipher"
    client = Mock()
    client.get_object.side_effect = lambda **kwargs: {"Body": BytesIO(payload)}
    patch.setattr(staging, "_client", lambda row=None: (client, {"endpoint": "https://storage.invalid", "region": "auto", "bucket": settings.AWS_STORAGE_BUCKET_NAME}))
    patch.setattr("apps.storage_capabilities.runtime.require_capability", lambda *args, **kwargs: None)
    patch.setattr("apps.operations.cloud_quotas.storage.reserve_upload", lambda *args, **kwargs: None)
    patch.setattr("apps.operations.cloud_quotas.storage.finalized_upload", lambda *args, **kwargs: None)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, "payload.age")
        path.write_bytes(payload)
        default = staging.store(path, owner=uuid.uuid4(), label="archive")
        named = staging.store(path, owner=uuid.uuid4(), label="archive", expires_at=at + timedelta(hours=5))
    rows = {staging.PREFIX + str(row.pk): row for row in ManagedStagedObject.objects.all()}
    assert rows[default].expires_at == at + timedelta(days=DAYS) and rows[default].available and rows[default].sha256 == hashlib.sha256(payload).hexdigest(), (case.name, rows[default].expires_at)
    assert rows[named].expires_at == at + timedelta(hours=5), case.name


def _quiesced_restore(decision):
    from apps.accounts.models import User
    from apps.backup.models import BackupArchive, DeploymentRecoveryState, RestoreOperation
    from django.utils import timezone
    actor = User.objects.create_superuser(username="r34d-wait-" + uuid.uuid4().hex[:8], password="secret")
    archive = BackupArchive.objects.create(scope=BackupArchive.Scope.DEPLOYMENT, requested_by=actor, status=BackupArchive.Status.AVAILABLE,
                                           object_key=f"backup-archives/deployment/{uuid.uuid4()}.tar.age", age_encrypted=True, expires_at=timezone.now() + timedelta(days=1))
    restore = RestoreOperation.objects.create(archive=archive, kind=RestoreOperation.Kind.ROLLBACK_IN_PLACE, requested_by=actor, stage=RestoreOperation.Stage.QUIESCED, decision=decision)
    DeploymentRecoveryState.objects.update_or_create(pk=1, defaults={"mode": DeploymentRecoveryState.Mode.QUIESCED, "active_restore": restore})
    return restore


def decision_window(case, patch):
    from django.conf import settings
    from django.db import connections
    from apps.backup.management.commands import backup_control
    from apps.backup.models import DeploymentRecoveryState, RestoreOperation
    start, seconds = case.now, 3
    clock = [start]
    patch.setattr("django.utils.timezone.now", lambda: clock[0])
    patch.setattr(settings, "BACKUP_DECISION_SECONDS", seconds, raising=False)
    patch.setattr(backup_control, "compute_restore_diff", lambda *, archive_using, within_snapshot: within_snapshot({"tables_changed": 0}))

    class Routed:
        databases = {}

        def __getitem__(self, alias):
            return connections["default"]

    patch.setattr(backup_control, "connections", Routed())
    sleeps = []

    def sleep(amount):
        sleeps.append(amount)
        clock[0] += timedelta(seconds=amount)

    patch.setattr(backup_control, "time", SimpleNamespace(sleep=sleep))

    def run(restore):
        command = backup_control.Command(stdout=StringIO())
        command._diff_wait(str(restore.pk), "archive_db")
        return command.stdout.getvalue().strip()

    deadline = start + timedelta(seconds=seconds)
    undecided = _quiesced_restore(RestoreOperation.Decision.PENDING)
    assert run(undecided) == "abort"
    undecided.refresh_from_db()
    # Polled strictly while now < deadline: exactly `seconds` one-second polls, aborted AT the deadline.
    assert sleeps == [1] * seconds and clock[0] == deadline, (case.name, sleeps, clock[0])
    assert undecided.decision_deadline_at == deadline and undecided.decision == RestoreOperation.Decision.ABORT, case.name
    assert undecided.stage == RestoreOperation.Stage.ABORTED and undecided.completed_at == deadline, (case.name, undecided.completed_at)
    state = DeploymentRecoveryState.objects.get(pk=1)
    assert state.mode == DeploymentRecoveryState.Mode.NORMAL and state.active_restore_id is None
    # A decision that landed before the window closed wins and nothing sleeps.
    sleeps.clear()
    clock[0] = start
    decided = _quiesced_restore(RestoreOperation.Decision.PROCEED)
    assert run(decided) == RestoreOperation.Decision.PROCEED and sleeps == [], case.name
    decided.refresh_from_db()
    assert decided.stage == RestoreOperation.Stage.QUIESCED and decided.decision_deadline_at is None, case.name
    assert decided.restore_diff == {}, case.name


def promotion(case, patch):
    from apps.backup import promotion as module
    from apps.backup.models import BackupArchive, BackupArtifactLedger, BackupArtifactComponent, PlatformBackupSettings
    at = case.now
    freeze(patch, at)
    row = PlatformBackupSettings.load()
    row.retention_days = DAYS
    row.save(update_fields=("retention_days", "updated_at"))
    from tests.backup import test_promotion_e5 as world
    real = BackupArchive

    class NoExpiry:
        """The e5 world builds its archive with an expiry; an archive's expiry is immutable, so build it without one."""
        Scope, Status = real.Scope, real.Status
        objects = SimpleNamespace(create=lambda **values: real.objects.create(**{**values, "expires_at": None}))

    patch.setattr(world, "BackupArchive", NoExpiry)
    with tempfile.TemporaryDirectory() as folder:
        _space, _none, archive, ledger, _size, _digest = world._final_verified(Path(folder))
    module.promote_verified_artifact(ledger.pk)
    archive.refresh_from_db()
    ledger.refresh_from_db()
    assert archive.status == BackupArchive.Status.AVAILABLE and archive.completed_at == at, (case.name, archive.completed_at)
    assert archive.expires_at == at + timedelta(days=DAYS), (case.name, archive.expires_at)
    assert ledger.state == BackupArtifactLedger.State.AVAILABLE and ledger.promoted_at == at, case.name
    assert set(BackupArtifactComponent.objects.filter(artifact=ledger).values_list("available_at", flat=True)) == {at}, case.name
    assert PlatformBackupSettings.load().last_success_at == at, case.name


def operation_lock(case, patch):
    import psycopg2
    from psycopg2.extensions import make_dsn, parse_dsn
    from apps.backup.managed import operation_lock as module
    from apps.backup.operation_lock import OperationLockUnavailable
    from config.cloud_database import django_database_spec
    patch.setattr("apps.backup.managed.admission.assert_binding", lambda *args, **_more: {})
    params = parse_dsn(make_dsn(**django_database_spec().kwargs()))
    params.pop("options", None)
    environment = {"DATABASE_URL": make_dsn(**params), "DATABASE_CONNECTION_MODE": "direct", "SPACEWORKS_DEPLOYMENT_ID": str(uuid.uuid4())}
    clock = [Fraction(case.now.timestamp()).limit_denominator(10**6)]
    sleeps = []

    def sleep(amount):
        sleeps.append(amount)
        clock[0] += Fraction(amount)

    patch.setattr(module, "time", SimpleNamespace(monotonic=lambda: clock[0], sleep=sleep))
    with module.managed_operation_lock(environ=environment) as first:
        first.assert_valid()
        try:
            with module.managed_operation_lock(environ=environment):
                raise AssertionError("second operation admitted")
        except OperationLockUnavailable:
            assert sleeps == [], (case.name, "a non-blocking contender must not wait")
        timeout = 1
        started = clock[0]
        try:
            with module.managed_operation_lock(environ=environment, blocking=True, timeout=timeout):
                raise AssertionError("blocking contender admitted")
        except OperationLockUnavailable:
            polls = len(sleeps)
        # Polls stop at the first check with monotonic >= start + timeout: 19 polls leave 0.05 * 19 < 1, the 20th reaches it.
        assert polls == 20 and clock[0] - started >= timeout and clock[0] - started - Fraction(0.05) < timeout, (case.name, polls, clock[0] - started)
    with module.managed_operation_lock(environ=environment) as after:
        after.assert_valid()


def capture(case, patch):
    from django.conf import settings
    from apps.backup.cloud_continuity import operation_guard
    from apps.backup.managed.capture import capture_pause
    from apps.backup.managed.models import ManagedCaptureState
    at = case.now
    clock = [at]
    patch.setattr("django.utils.timezone.now", lambda: clock[0])
    from django.test import override_settings
    stack = override_settings(BACKUP_PRESIGN_DRAIN_SECONDS=2, TENANT_MIGRATION_PRESIGN_DRAIN_SECONDS=0, MANAGED_UPLOAD_TRANSFER_BOUND_SECONDS=3)
    stack.enable()
    ManagedCaptureState.objects.get_or_create(pk=1)
    sleeps = []

    def sleep(amount):
        sleeps.append(amount)
        # The fifth whole-second sleep stops one microsecond short, so the strict `now < drain_until` must sleep once more.
        shorter = amount - 1e-06 if len(sleeps) == 5 else amount
        clock[0] += timedelta(seconds=shorter)

    class Guard:
        def assert_valid(self):
            pass

    owner, guard = uuid.uuid4(), Guard()
    try:
        with operation_guard(guard):
            with capture_pause(owner, sleep=sleep):
                drain_until = ManagedCaptureState.objects.get(pk=1).drain_until
                assert drain_until == at + timedelta(seconds=5), (case.name, drain_until)
                assert clock[0] == drain_until and sleeps == [1, 1, 1, 1, 1, 1e-06], (case.name, sleeps, clock[0])
    finally:
        stack.disable()
    assert clock[0] == drain_until and ManagedCaptureState.objects.get(pk=1).paused_by is None, case.name


def _window_probe(case, verify, owner, page, start, end):
    """A working session one microsecond outside either end of the owner window is refused, the original session verifies (triggers off: the verifier exists for restored rows that bypassed them)."""
    from django.db import connection
    from apps.backup.build_errors import BackupBuildError
    from apps.events.models_website import EventSession
    session = page.sessions.get()
    original = {"starts_at": session.starts_at, "ends_at": session.ends_at}
    assert verify(using="default") == 1, case.name
    with connection.cursor() as cursor:
        cursor.execute("SET session_replication_role = replica")
    try:
        for values, side in (({"starts_at": start - EDGE}, "before"), ({"starts_at": start, "ends_at": end + EDGE}, "after")):
            EventSession.objects.filter(pk=session.pk).update(**values)
            try:
                verify(using="default")
            except BackupBuildError as refusal:
                assert "working session outside owner window" in str(refusal), (case.name, str(refusal))
            else:
                raise AssertionError((case.name, owner, "expected a refusal one microsecond " + side + " the window"))
        EventSession.objects.filter(pk=session.pk).update(**original)
        assert verify(using="default") == 1, (case.name, owner)
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SET session_replication_role = DEFAULT")


def event_pages(case, patch):
    from apps.backup.event_page_verification import verify_event_pages
    from apps.events.models import EventSeries
    from apps.events.models_website import EventPage
    from apps.events.services_website import save_content, set_release
    from apps.events.website_projection import window
    from tests.events.collab_helpers import make_staff
    from tests.events.ticketing_helpers import event_space, open_event
    from tests.events.website_helpers import session as session_payload
    space = event_space("r34d-pages-" + case.name)
    space.enabled_features += ["events.website"]
    space.save(update_fields=["enabled_features"])
    actor = make_staff(space)
    # Event owner: the window is the event's stored instants.
    event = open_event(space)
    save_content(event, actor=actor, data={"revision": 0, "sections": [], "sessions": [session_payload(event)]})
    page = EventPage.objects.get(event=event)
    set_release(event, actor=actor, released=True, revision=page.revision)
    _window_probe(case, verify_event_pages, "event", page, event.starts_at, event.ends_at)
    # Series owner: the window is the local dtstart wall time in recurrence_timezone (New York local midnight of the scenario day) for duration_minutes.
    series = EventSeries.objects.create(makerspace=space, title="r34d series", recurrence_timezone="America/New_York", dtstart_local_date=case.date,
                                        dtstart_local_time=time(0, 0), recurrence_rule="FREQ=DAILY;COUNT=2", duration_minutes=120, status="published")
    start, end = window(series)
    assert start == case.bounds[0] and end == start + timedelta(minutes=120), (case.name, start)
    save_content(series, actor=actor, data={"revision": 0, "sections": [], "sessions": [{
        "slug": "talk", "title": "Talk", "body": "", "track": None, "room": None, "speakers": [], "visibility": "published",
        "starts_at": start, "ends_at": start + timedelta(minutes=30)}]})
    series_page = EventPage.objects.get(series=series)
    set_release(series, actor=actor, released=True, revision=series_page.revision)
    # Both pages exist now: verify_event_pages counts them (2), so probe through a per-page wrapper.
    _window_probe(case, lambda using: verify_event_pages(using=using) - 1, "series", series_page, start, end)


_B = "backup."
CASES = {
    key(_B + "managed.staging", "store"): store,
    "apps/backup/management/commands/backup_control.py::Command._diff_wait.wait_for_decision": decision_window,
    key(_B + "promotion", "_promote_atomic"): promotion,
    key(_B + "managed.operation_lock", "managed_operation_lock"): operation_lock,
    key(_B + "managed.capture", "capture_pause"): capture,
    key(_B + "event_page_verification", "verify_event_pages"): event_pages,
}
# Real commits: the lock needs autocommit connections; the website draft is finalised by on-commit hooks.
TRANSACTIONAL_CASES = {name for name in CASES if "operation_lock" in name or "verify_event_pages" in name}
DATABASE_CASES = set(CASES) - TRANSACTIONAL_CASES

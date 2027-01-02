"""Round 11, lane ``ad2``, shard 5: backup archives, leases and drills; device commands and enrollments.

Every window here is a stored instant compared with ``now`` (live strictly before it) or an ELAPSED duration added to
``now`` (download TTL, lease seconds, retry back-off, drill interval in days), so the boundary is one microsecond and
DST never moves it. The REAL function runs against persisted rows in the New York scenario space at ``end - 1us``,
``end`` and ``end + 1us`` (or with the function's own injected ``now``); storage deletes are stubbed because the
bytes are not the subject. Expected values are literals. All entries are ``DATABASE_CASES``.
"""
import hashlib
from datetime import timedelta
from uuid import uuid4

from django.conf import settings

from tests.census.round11_ad2_world_census_D04 import DAY, edges, fill, freeze, register, seed_world


def archive(world, **columns):
    from apps.backup.models import BackupArchive

    columns.setdefault("status", BackupArchive.Status.AVAILABLE)
    if columns.get("expires_at"):
        columns.setdefault("completed_at", columns["expires_at"] - 30 * DAY)
    return BackupArchive.objects.create(scope=BackupArchive.Scope.MAKERSPACE, makerspace=world.space,
                                        object_key="census/" + uuid4().hex, **columns)


def replacement(world, end):
    """The newest good archive of a scope never expires (commit c08e44f14), so the archive under test gets a newer one."""
    return archive(world, expires_at=end + 400 * DAY)


def download_issue(case, patch):
    from rest_framework.exceptions import ValidationError

    world, end = seed_world(case.now), case.bounds[1]
    replacement(world, end)
    for at, ok in zip(edges(case), (True, False, False), strict=True):
        row = archive(world, expires_at=end)
        freeze(patch, at)
        yield (row, world.actor), {}, (at + timedelta(seconds=settings.BACKUP_DOWNLOAD_TTL_SECONDS) if ok
                                       else ValidationError), lambda issued: issued[1]
    pending = archive(world, status="pending", expires_at=end + DAY)
    yield (pending, world.actor), {}, ValidationError, None  # only an AVAILABLE archive is ever downloadable


def download_consume(case, patch):
    from apps.backup.services_access import DownloadTokenError

    world, end = seed_world(case.now), case.bounds[1]
    replacement(world, end)
    for at, ok in zip(edges(case), (True, False, False), strict=True):  # the bearer token's own expiry
        raw = "census-" + uuid4().hex
        row = archive(world, expires_at=end + DAY, download_token_digest=hashlib.sha256(raw.encode()).hexdigest(),
                      download_token_expires_at=end)
        freeze(patch, at)
        yield (row.pk, raw), {}, (True if ok else DownloadTokenError), lambda found: found.pk == row.pk
        if ok:
            assert type(row).objects.get(pk=row.pk).download_token_consumed_at == at
            yield (row.pk, raw), {}, DownloadTokenError, None  # single use
    for at, ok in zip(edges(case), (True, False, False), strict=True):  # the archive's own retention
        raw = "census-" + uuid4().hex
        row = archive(world, expires_at=end, download_token_digest=hashlib.sha256(raw.encode()).hexdigest(),
                      download_token_expires_at=end + DAY)
        freeze(patch, at)
        yield (row.pk, raw), {}, (True if ok else DownloadTokenError), lambda found: found.pk == row.pk


def purge_archives(case, patch):
    from apps.backup import storage
    from apps.backup.models import BackupArchive

    world, end = seed_world(case.now), case.bounds[1]
    patch.setattr(storage, "stream_verify", lambda key, **expected: None)  # the newer backup reads back whole
    patch.setattr(storage, "delete_archive", lambda key: True)
    patch.setattr(storage, "delete_archive_prefix", lambda prefix: True)
    waiting = archive(world, status="pending", expires_at=end - DAY)
    replacement(world, end)
    for at, gone in zip(edges(case), (0, 1, 1), strict=True):
        row = archive(world, expires_at=end)
        freeze(patch, at)
        yield (), {}, gone, None
        assert BackupArchive.objects.filter(pk=row.pk).exists() is (not gone), at
        BackupArchive.objects.filter(pk=row.pk).delete()
    assert BackupArchive.objects.filter(pk=waiting.pk).exists()  # a build in flight is never pruned underneath


def lease_row(holder, until):
    from apps.backup.models import BackupLease

    row, _ = BackupLease.objects.get_or_create(name="deployment-backup")
    BackupLease.objects.filter(pk=row.pk).update(holder=holder, leased_until=until)
    return row


def lease_claim(case, patch):
    from apps.backup.models import BackupLease

    end, holder, taker = case.bounds[1], uuid4(), uuid4()
    for at, taken in zip(edges(case), (False, True, True), strict=True):  # a lease holds strictly before its end
        lease_row(holder, end)
        freeze(patch, at)
        yield (taker,), {}, taken, None
        stored = BackupLease.objects.get(name="deployment-backup")
        assert (stored.holder, stored.leased_until) == ((taker, at + timedelta(seconds=settings.BACKUP_LEASE_SECONDS))
                                                        if taken else (holder, end)), at


def lease_renew(case, patch):
    from apps.backup.models import BackupLease

    end, holder = case.bounds[1], uuid4()
    lease_row(holder, end)
    for at in edges(case):
        freeze(patch, at)
        yield (holder,), {}, True, None
        assert BackupLease.objects.get(name="deployment-backup").leased_until == \
            at + timedelta(seconds=settings.BACKUP_LEASE_SECONDS), at  # elapsed seconds from now, never a local day
        yield (uuid4(),), {}, False, None  # a holder that does not own the lease renews nothing


def staged_cleanup(case, patch):
    from types import SimpleNamespace as NS

    from apps import object_storage
    from apps.backup.managed import staging
    from apps.backup.managed.models_staging import ManagedStagedObject

    end = case.bounds[1]
    patch.setattr(staging, "cleanup_client", lambda row: (NS(close=lambda: None), "census-bucket", None))
    patch.setattr(object_storage, "delete_all_versions", lambda *args, **kwargs: None)
    for at, gone in zip(edges(case), (0, 1, 1), strict=True):
        row = ManagedStagedObject.objects.create(owner=uuid4(), label="census", identity={}, expires_at=end,
                                                 object_key="census/" + uuid4().hex, available=True)
        freeze(patch, at)
        yield (), {}, gone, None
        stored = ManagedStagedObject.objects.get(pk=row.pk)
        # A swept receipt is stamped now and retried 360 ELAPSED minutes later; an unexpired row is untouched.
        assert (stored.deleted_at, stored.retry_at) == ((at, at + timedelta(minutes=360)) if gone else (None, None)), at
        # Receipts are permanent (a trigger refuses DELETE): park this one past every probe instant instead.
        ManagedStagedObject.objects.update(retry_at=end + 30 * DAY)


def due_drill(case, patch):
    from apps.backup import restore_drill
    from apps.backup.models import PlatformBackupSettings
    from apps.backup.models_drill import RestoreDrillReport
    from apps.backup.space_restore_plan import READABLE_FORMATS

    world, end = seed_world(case.now), case.bounds[1]
    patch.setattr(restore_drill, "drills_configured", lambda: True)
    row = PlatformBackupSettings.load()
    row.restore_drill_interval_days = 7
    row.save()
    held = archive(world, format=sorted(READABLE_FORMATS)[0], manifest={"server_restorable": True},
                   completed_at=case.bounds[0], expires_at=end + 30 * DAY)
    RestoreDrillReport.objects.create(makerspace=world.space, makerspace_id_snapshot=world.space.pk,
                                      archive=held, archive_id_snapshot=held.pk, outcome="passed",
                                      started_at=end - timedelta(days=7))  # last drill exactly 7 ELAPSED days before end
    for at, due in zip(edges(case), (False, True, True), strict=True):
        yield (), {"now": at}, (held.pk if due else None), lambda found: found and found.pk
    row.restore_drill_interval_days = 0
    row.save()
    yield (), {"now": end}, None, None  # an interval of 0 days switches drills off


def device_world(case):
    from apps.devices.models import Device

    world = seed_world(case.now)
    return world, fill(Device, {type(world.space): world.space}, kind="printer", name="Census " + uuid4().hex[:6])


def lease_expiry(case, patch):
    from apps.devices.models import DeviceCommand

    world, device = device_world(case)
    end = case.bounds[1]
    for at, expired in zip(edges(case), (False, True, True), strict=True):  # a lease is live strictly before its end
        row = DeviceCommand.objects.create(makerspace=world.space, device=device, device_key_version=device.key_version,
                                           status="leased", attempts=1, lease_token_digest="d" * 64,
                                           lease_expires_at=end)
        yield (world.space, device, row, at), {}, expired, None
        stored = DeviceCommand.objects.get(pk=row.pk)
        # Back to the queue, retried 2**attempts ELAPSED seconds after the instant it was found lapsed.
        assert (stored.status, stored.next_attempt_at, stored.lease_expires_at) == (
            ("queued", at + timedelta(seconds=2), None) if expired else ("leased", row.next_attempt_at, end)), at
        DeviceCommand.objects.all().delete()


def open_enrollment(case, patch):
    from apps.devices.models import DeviceEnrollment

    world, device = device_world(case)
    first = None
    for at in edges(case):
        yield (world.actor, world.space, device), {"now": at}, at + timedelta(seconds=settings.DEVICE_ENROLLMENT_TTL_SECONDS), \
            lambda out: out[0].expires_at
        first = first or DeviceEnrollment.objects.order_by("created_at", "pk").first()
    # Opening the next enrollment revokes the open one at that exact instant: only the last stays open.
    assert DeviceEnrollment.objects.filter(device=device, revoked_at__isnull=True).count() == 1
    assert DeviceEnrollment.objects.get(pk=first.pk).revoked_at == edges(case)[1]


def adapter_command(world, device, binding, **columns):
    from apps.devices.models import AdapterCommand

    return AdapterCommand.objects.create(makerspace=world.space, device=device, binding=binding,
                                         device_key_version=device.key_version, capability="control", command="on",
                                         **columns)


def adapter_world(case):
    from apps.devices.models import AdapterBinding

    world, device = device_world(case)
    binding = fill(AdapterBinding, {type(world.space): world.space, type(device): device}, target_type="door",
                   target_id="census-door", capabilities=["control"])
    return world, device, binding


def adapter_release(case, patch):
    from apps.devices.models import AdapterCommand

    world, device, binding = adapter_world(case)
    end = case.bounds[1]
    for at, lapsed in zip(edges(case), (False, True, True), strict=True):
        queued = adapter_command(world, device, binding, expires_at=end)
        leased = adapter_command(world, device, binding, status="leased", lease_token_digest="d" * 64,
                                 lease_expires_at=end, expires_at=end + DAY)
        yield (device, at), {}, None, None
        stored_queued, stored_leased = (AdapterCommand.objects.get(pk=row.pk) for row in (queued, leased))
        assert (stored_queued.status, stored_queued.completed_at) == (("expired", at) if lapsed else ("queued", None)), at
        assert (stored_leased.status, stored_leased.lease_expires_at) == \
            (("queued", None) if lapsed else ("leased", end)), at
        AdapterCommand.objects.all().delete()


TABLE = (
    ("backup.services_access", "issue_download_token", download_issue),
    ("backup.services_access", "consume_download_token", download_consume),
    ("backup.services_access", "purge_expired_archives", purge_archives),
    ("backup.services_lease", "_claim_lease", lease_claim),
    ("backup.services_lease", "_renew_lease", lease_renew),
    ("backup.managed.staging", "cleanup", staged_cleanup),
    ("backup.restore_drill", "due_archive", due_drill),
    ("devices.services_commands", "expire_lease", lease_expiry),
    ("devices.services_enrollment", "open_enrollment", open_enrollment),
    ("devices.services_adapter_commands", "_release_expired", adapter_release),
    # The TTL rule of the next command moved to devices.command_fetch.fetch_rows: proven with it in round11_r42_09.
)
CASES = register(TABLE)
DATABASE_CASES = set(CASES)

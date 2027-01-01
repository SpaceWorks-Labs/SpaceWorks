"""Round 16 shard 04 (decisions 760, 898): the backup offsite journal and the restore-window services (persisted rows; these tables are deployment-wide, no tenant).

Each check builds FRESH rows, freezes ``timezone.now`` at ``end - 1us``, ``end``, ``end + 1us`` (``end`` = the scenario day's New York end) and asserts the real function's outcome:

* ``offsite_push._claim``  a pending upload is claimed when ``next_attempt_at <= now``; an uploading one only when its lease ``claimed_until < now`` (STRICT)
* ``offsite_push._record_failure``  the retry is due at ``now + backoff(attempts)`` (an exact instant, state back to pending)
* ``offsite_push._record_verified``  ``verified_at`` / ``uploaded_at`` / the destination's ``last_success_at`` are all the instant of the call
* ``offsite_retention.prune_offsite_copies``  a verified copy is pruned when ``expires_at <= now`` and a newer verified copy protects the destination
* ``services_runs._claim_scheduled_window``  the nightly window opens again 20 hours after the last one (``last_scheduled_at <= now - 20h``)
* ``restore_services.request_restore``  an archive is restorable while ``expires_at > now``
* ``restore_services.decide_restore``  a quiesced restore whose ``decision_deadline_at <= now`` is aborted by the clock, never decided
* ``restore_services.record_restore_diff``  the decision window ends ``BACKUP_DECISION_SECONDS`` after the call
"""
from datetime import timedelta
from uuid import uuid4

from django.conf import settings

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)
LONG = timedelta(days=3650)


def edges(case):
    end = case.bounds[1]
    return end, (end - EDGE, end, end + EDGE)


def upload(case, destination=None, **given):
    from apps.backup.models import BackupDestinationUpload
    values = {"scope_snapshot": "deployment", "archive_completed_at_snapshot": case.now, "expires_at": case.now + LONG,
              "next_attempt_at": case.now, **given}
    if destination is not None:
        values["destination"] = destination
    return fill(BackupDestinationUpload, {}, **values)


def claim(invoke, case, patch):
    from apps.backup.models import BackupDestinationUpload as Upload
    end, probes = edges(case)
    for state, field, due in ((Upload.State.PENDING, "next_attempt_at", (False, True, True)),
                              (Upload.State.UPLOADING, "claimed_until", (False, False, True))):
        for at, owed in zip(probes, due, strict=True):
            row = upload(case, state=state, **{field: end})
            freeze(patch, at)
            holder = invoke(row.pk)
            assert (holder is not None) is owed, (state, case.name, at)
            row.refresh_from_db()
            if owed:
                assert row.state == Upload.State.UPLOADING and row.holder == holder, (state, case.name, at)
                assert row.claimed_until > at and row.attempts == 1, (state, case.name, at)
            else:
                assert row.state == state and row.attempts == 0, (state, case.name, at)


def record_failure(invoke, case, patch):
    from apps.backup.models import BackupDestinationUpload as Upload
    from apps.backup.offsite_push import backoff_seconds
    end, probes = edges(case)
    for at in probes:
        holder = uuid4()
        row = upload(case, state=Upload.State.UPLOADING, holder=holder, claimed_until=end, attempts=3)
        freeze(patch, at)
        invoke(row, holder, "offsite_failed")
        row.refresh_from_db()
        assert row.state == Upload.State.PENDING and row.holder is None, (case.name, at)
        assert row.next_attempt_at == at + timedelta(seconds=backoff_seconds(3)), (case.name, at)


def record_verified(invoke, case, patch):
    from apps.backup.models import BackupDestination, BackupDestinationUpload as Upload
    end, probes = edges(case)
    for at in probes:
        holder = uuid4()
        row = upload(case, state=Upload.State.UPLOADING, holder=holder, claimed_until=end, attempts=1)
        freeze(patch, at)
        invoke(row, holder, 5, "ab" * 32)
        row.refresh_from_db()
        assert row.state == Upload.State.BYTES_VERIFIED and row.verified_size_bytes == 5, (case.name, at)
        assert row.verified_at == at and row.uploaded_at == at, (case.name, at)
        assert BackupDestination.objects.get(pk=row.destination_id).last_success_at == at, (case.name, at)


def prune(invoke, case, patch):
    from apps.backup import offsite_client
    from apps.backup.models import BackupDestination, BackupDestinationUpload as Upload
    patch.setattr(offsite_client, "destination_client", lambda destination: object())
    patch.setattr(offsite_client, "delete_remote", lambda *args, **kwargs: None)
    end, probes = edges(case)
    for at, due in zip(probes, (False, True, True), strict=True):
        destination = fill(BackupDestination, {})
        facts = {"state": Upload.State.BYTES_VERIFIED, "verified_at": case.now, "verified_size_bytes": 1}
        old = upload(case, destination, expires_at=end, archive_completed_at_snapshot=case.now - DAY, **facts)
        newer = upload(case, destination, expires_at=end + LONG, archive_completed_at_snapshot=case.now, **facts)
        freeze(patch, at)
        invoke()
        old.refresh_from_db()
        newer.refresh_from_db()
        assert (old.state == Upload.State.DELETED) is due, (case.name, at)
        assert newer.state == Upload.State.BYTES_VERIFIED, (case.name, at)
        Upload.objects.filter(destination=destination).update(expires_at=end + LONG)  # keep later probes clear of this pair


def window(invoke, case, patch):
    from apps.backup.models import PlatformBackupSettings
    end, probes = edges(case)
    for at, opens in zip(probes, (False, True, True), strict=True):
        PlatformBackupSettings.objects.update_or_create(
            pk=1, defaults={"automatic_backups_enabled": True, "last_scheduled_at": end - timedelta(hours=20)})
        freeze(patch, at)
        assert invoke() is opens, (case.name, at)
        if opens:
            assert PlatformBackupSettings.objects.get(pk=1).last_scheduled_at == at, (case.name, at)
    PlatformBackupSettings.objects.filter(pk=1).update(automatic_backups_enabled=False, last_scheduled_at=None)
    assert invoke() is False, case.name
    PlatformBackupSettings.objects.filter(pk=1).update(automatic_backups_enabled=True)
    assert invoke() is True, case.name


def _archive(expires_at):
    from apps.backup.digests import SUPPORTED_ARCHIVE_FORMATS
    from apps.backup.models import BackupArchive
    return fill(BackupArchive, {}, scope="deployment", status="available", expires_at=expires_at,
                manifest={"format": sorted(SUPPORTED_ARCHIVE_FORMATS)[0]})


def _recovery(mode):
    from apps.backup.models import DeploymentRecoveryState
    DeploymentRecoveryState.objects.update_or_create(pk=1, defaults={"mode": mode, "active_restore": None})


def _actor():
    from apps.accounts.models import User
    return User.objects.create_user(username="r16-" + uuid4().hex[:10], email=uuid4().hex[:10] + "@example.test")


def request(invoke, case, patch):
    from django.core.exceptions import ValidationError as DjangoError
    from rest_framework.exceptions import ValidationError as DrfError
    from apps.backup.models import DeploymentRecoveryState as State, RestoreOperation
    patch.setattr("apps.backup.cloud_operations.require_host", lambda *args, **kwargs: None)
    end, probes = edges(case)
    actor = _actor()
    for at, live in zip(probes, (True, False, False), strict=True):
        RestoreOperation.objects.all().delete()
        _recovery(State.Mode.NORMAL)
        archive = _archive(end)
        # The newest good archive outlives its expiry (decision 2202), so the expiry rule shows on a superseded one.
        type(archive).objects.filter(pk=archive.pk).update(completed_at=case.now)
        newer = _archive(end + LONG)
        type(archive).objects.filter(pk=newer.pk).update(completed_at=case.now + DAY)
        freeze(patch, at)
        try:
            got = invoke(actor, archive, RestoreOperation.Kind.DISASTER).archive_id == archive.pk
        except (DjangoError, DrfError):
            got = False
        assert got is live, (case.name, at)


def _quiesced(case, deadline):
    from apps.backup.models import DeploymentRecoveryState as State, RestoreOperation
    restore = fill(RestoreOperation, {}, archive=_archive(case.now + LONG), kind="disaster", stage="quiesced",
                   decision=RestoreOperation.Decision.PENDING, decision_deadline_at=deadline)
    State.objects.update_or_create(pk=1, defaults={"mode": State.Mode.QUIESCED, "active_restore": restore})
    return restore


def decide(invoke, case, patch):
    from apps.backup.models import RestoreOperation
    end, probes = edges(case)
    actor = _actor()
    for at, expired in zip(probes, (False, True, True), strict=True):
        restore = _quiesced(case, end)
        freeze(patch, at)
        invoke(actor, restore.pk, "proceed")
        restore.refresh_from_db()
        assert (restore.stage == RestoreOperation.Stage.ABORTED) is expired, (case.name, at)
        assert (restore.decision == RestoreOperation.Decision.PROCEED) is not expired, (case.name, at)
        assert (restore.completed_at == at) is expired, (case.name, at)


def record_diff(invoke, case, patch):
    end, probes = edges(case)
    for at in probes:
        restore = _quiesced(case, None)
        freeze(patch, at)
        invoke(restore.pk, {"added": 1})
        restore.refresh_from_db()
        assert restore.decision_deadline_at == at + timedelta(seconds=settings.BACKUP_DECISION_SECONDS), (case.name, at)


_P, _R, _S = "backup.offsite_push", "backup.restore_services", "backup.offsite_retention"
_TABLE = ((_P, "_claim", claim), (_P, "_record_failure", record_failure), (_P, "_record_verified", record_verified),
          (_S, "prune_offsite_copies", prune), ("backup.services_runs", "_claim_scheduled_window", window),
          (_R, "request_restore", request), (_R, "decide_restore", decide), (_R, "record_restore_diff", record_diff))
CASES = {key(module, name): callable_case(key(module, name), witness) for module, name, witness in _TABLE}
DATABASE_CASES = set(CASES)


# The function no longer reads a clock, so its key is not a registry case; the proof still runs
# (test_moved_time_rules_de_census_D04).
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/backup/restore_services.py::request_restore",  # the expiry rule is backup.retention.is_usable
)}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)

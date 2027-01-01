"""Round 16 shard 10 (decisions 760, 898): offsite push admission, enqueue, the rollback journal and the quarantine stamp (backup, deployment-wide rows).

Each check freezes ``timezone.now`` at ``end - 1us``, ``end``, ``end + 1us`` (``end`` = the scenario day's New York end) over FRESH rows:

* ``offsite_push._push_one``  a copy whose archive expires AT ``now`` (``expires_at <= now``) is abandoned instead of pushed; before that the push is attempted (an offline destination records a retry)
* ``offsite_enqueue.enqueue_offsite_uploads``  an available archive is queued only while ``expires_at > now``; the journal row is due now and expires ``retention_days`` after the archive completed
* ``object_restore._journal``  every journal line is stamped with the instant of the write
* ``object_restore._prepare_rollback``  a rollback object is kept for 7 days from the call
* ``recovery.enter_quarantine``  ``quarantined_at`` and the restore's ``completed_at`` are the instant of the call
"""
import json
import tempfile
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)
LONG = timedelta(days=3650)


def edges(case):
    end = case.bounds[1]
    return end, (end - EDGE, end, end + EDGE)


def archive(expires_at, **given):
    from apps.backup.models import BackupArchive
    # The newest good archive of a scope never expires (commit c08e44f14), so the archive under test gets a newer one.
    fill(BackupArchive, {}, scope="deployment", status="available", expires_at=expires_at + timedelta(days=400),
         completed_at=expires_at + timedelta(days=400), archive_sha256="cd" * 32, size_bytes=5)
    given.setdefault("completed_at", expires_at - timedelta(days=30))
    return fill(BackupArchive, {}, scope="deployment", status="available", expires_at=expires_at, archive_sha256="ab" * 32, size_bytes=5,
                **given)


def push_one(invoke, case, patch):
    from apps.backup import offsite_client
    from apps.backup.models import BackupDestinationUpload as Upload
    end, probes = edges(case)

    def offline(destination):
        raise offsite_client.OffsiteDestinationError("offline")
    patch.setattr(offsite_client, "destination_client", offline)
    for at, abandoned in zip(probes, (False, True, True), strict=True):
        holder, source = uuid4(), archive(end)
        row = fill(Upload, {}, scope_snapshot="deployment", archive_id_snapshot=source.pk, archive_completed_at_snapshot=case.now,
                   expires_at=case.now + LONG, next_attempt_at=case.now, state=Upload.State.UPLOADING, holder=holder, claimed_until=end,
                   attempts=1)
        freeze(patch, at)
        invoke(row.pk, holder)
        row.refresh_from_db()
        assert (row.state == Upload.State.ABANDONED) is abandoned, (case.name, at)
        assert (row.state == Upload.State.PENDING and row.last_error_code == "offline") is not abandoned, (case.name, at)


def enqueue(invoke, case, patch):
    from apps.backup.models import BackupDestination, BackupDestinationUpload as Upload
    end, probes = edges(case)
    for at, queued in zip(probes, (True, False, False), strict=True):
        Upload.objects.all().delete()
        BackupDestination.objects.all().delete()
        destination = fill(BackupDestination, {}, retention_days=30)
        source = archive(end, completed_at=case.now)
        freeze(patch, at)
        invoke()
        rows = list(Upload.objects.filter(archive_id_snapshot=source.pk))
        assert bool(rows) is queued, (case.name, at)
        if queued:
            assert rows[0].destination_id == destination.pk and rows[0].next_attempt_at == at, (case.name, at)
            assert rows[0].expires_at == case.now + timedelta(days=30), (case.name, at)


def journal(invoke, case, patch):
    end, probes = edges(case)
    for at in probes:
        freeze(patch, at)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "nested", "journal.jsonl")
            invoke(path, {"effect": "census"})
            line = json.loads(path.read_text().splitlines()[0])
        assert line["at"] == at.isoformat() and line["effect"] == "census", (case.name, at)


def prepare_rollback(invoke, case, patch):
    from apps.backup import object_restore, storage
    from apps.backup.models import RestoreOperation, RestoreRollbackObject
    end, probes = edges(case)
    patch.setattr(storage, "client", lambda: object())
    patch.setattr(storage, "ensure_versioning_or_quiescence", lambda bucket: "versioned")
    patch.setattr(object_restore, "_head", lambda client, bucket, key: None)
    patch.setattr(object_restore.object_restore_versions, "current_delete_marker_version_id", lambda *args: "")
    for at in probes:
        restore = fill(RestoreOperation, {}, archive=archive(end + LONG), kind="disaster")
        freeze(patch, at)
        with tempfile.TemporaryDirectory() as folder:
            row = invoke(restore, {"key": "census/" + uuid4().hex, "bucket_kind": RestoreRollbackObject.BucketKind.PRIVATE}, Path(folder, "j.jsonl"))
        assert row.expires_at == at + timedelta(days=7), (case.name, at)


def quarantine(invoke, case, patch):
    from apps.backup.models import RestoreOperation
    end, probes = edges(case)
    for at in probes:
        restore = fill(RestoreOperation, {}, archive=archive(end + LONG), kind="disaster", stage="validating")
        freeze(patch, at)
        state = invoke(restore, "census")
        restore.refresh_from_db()
        assert state.quarantined_at == at and restore.completed_at == at, (case.name, at)
        assert restore.stage == RestoreOperation.Stage.RESTORED_QUARANTINED, (case.name, at)


_P, _E, _O, _R = "backup.offsite_push", "backup.offsite_enqueue", "backup.object_restore", "backup.recovery"
_TABLE = ((_P, "_push_one", push_one), (_E, "enqueue_offsite_uploads", enqueue), (_O, "_journal", journal),
          (_O, "_prepare_rollback", prepare_rollback), (_R, "enter_quarantine", quarantine))
CASES = {key(module, name): callable_case(key(module, name), witness) for module, name, witness in _TABLE}
DATABASE_CASES = set(CASES) - {key(_O, "_journal")}

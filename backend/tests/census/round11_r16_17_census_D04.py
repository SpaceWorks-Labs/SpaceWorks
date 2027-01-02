"""Round 16 shard 17 (decisions 760, 898): backup rollback-object cleanup and the managed capture-pause recovery (deployment-wide rows).

Each check freezes ``timezone.now`` at ``end - 1us``, ``end``, ``end + 1us`` (``end`` = the scenario day's New York end) over FRESH rows:

* ``object_restore_cleanup._clean``  a rollback object of a settled restore is removed once ``expires_at <= now`` (the expiry instant itself is due)
* ``admin_keys.BackupKeyFingerprintAdmin._request_reencryption``  starting stamps ``reencrypt_requested_at`` with the instant of the click; stopping clears it
* ``managed.recovery.recover_pause``  an abandoned capture pause may be reconciled only once its drain is complete (``now >= drain_until``; ``now < drain_until`` refuses)
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

HOUR, LONG = timedelta(hours=1), timedelta(days=3650)
GUARD = NS(assert_valid=lambda: None)


def edges(case):
    end = case.bounds[1]
    return end, (end - EDGE, end, end + EDGE)


def clean(invoke, case, patch):
    from unittest.mock import Mock

    from django.conf import settings

    from apps.backup import object_restore, storage
    from apps.backup.models import DeploymentRecoveryState, RestoreRollbackObject
    from tests.census.round11_fxred9_backup_census_D04 import recovery_rows

    end, probes = edges(case)
    DeploymentRecoveryState.objects.update_or_create(pk=1, defaults={"mode": DeploymentRecoveryState.Mode.NORMAL, "active_restore": None})
    client = Mock()
    patch.setattr(storage, "client", lambda: client)
    delete = Mock()
    patch.setattr(object_restore, "delete_all_versions", delete)
    for at, due in zip(probes, (False, True, True), strict=True):
        row = recovery_rows("completed", archive_expires_at=end + LONG, object_expires_at=end)
        candidates = RestoreRollbackObject.objects.filter(pk=row.pk)
        freeze(patch, at)
        delete.reset_mock()
        assert invoke(candidates, limit=10, guard=GUARD, scheduled=True) == int(due)
        assert candidates.exists() is (not due)
        if due:
            delete.assert_called_once_with(client, bucket=settings.AWS_STORAGE_BUCKET_NAME, key=row.copy_key)
        else:
            delete.assert_not_called()


def request_reencryption(invoke, case, patch):
    from apps.accounts.models import User
    from apps.backup.models import PlatformBackupSettings
    end, probes = edges(case)
    actor = User.objects.create_superuser(username="r16-key-" + uuid4().hex[:8], password=None)
    patch.setattr("apps.backup.tasks.reencrypt_archives_task.delay", lambda *args, **kwargs: None)
    admin = NS(message_user=lambda *args, **kwargs: None)
    for at in probes:
        freeze(patch, at)
        invoke(admin, NS(user=actor), start=True)
        assert PlatformBackupSettings.objects.get(pk=1).reencrypt_requested_at == at, (case.name, at)
        invoke(admin, NS(user=actor), start=False)
        assert PlatformBackupSettings.objects.get(pk=1).reencrypt_requested_at is None, (case.name, at)


def recover(invoke, case, patch):
    from apps.accounts.models import User
    from apps.backup.managed.models import ManagedCaptureState
    from apps.backup.managed.writers import WriterFenceError
    end, probes = edges(case)
    actor = User.objects.create_superuser(username="r16-root-" + uuid4().hex[:8], password=None)
    for at, drained in zip(probes, (False, True, True), strict=True):
        owner = uuid4()
        ManagedCaptureState.objects.update_or_create(pk=1, defaults={"generation": 1, "paused_by": owner, "paused_at": end - HOUR,
                                                                      "drain_until": end})
        freeze(patch, at)
        try:
            invoke(owner, GUARD, actor)
            got = True
        except WriterFenceError:
            got = False
        assert got is drained, (case.name, at)
        assert (ManagedCaptureState.objects.get(pk=1).paused_by is None) is drained, (case.name, at)


_CLEAN, _RECOVER = key("backup.object_restore_cleanup", "_clean"), key("backup.managed.recovery", "recover_pause")
_KEYS = key("backup.admin_keys", "BackupKeyFingerprintAdmin._request_reencryption")
CASES = {_CLEAN: callable_case(_CLEAN, clean), _RECOVER: callable_case(_RECOVER, recover),
         _KEYS: callable_case(_KEYS, request_reencryption)}
DATABASE_CASES = set(CASES)

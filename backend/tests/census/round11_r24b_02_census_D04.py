"""Round 24B shard 02 (decisions 627, 760, 996): deployment / space restore journal stamps are ELAPSED instants from the call clock.

Fresh rows per probe (``end - 1us``, ``end``, ``end + 1us``); the stored column must equal the frozen clock:

* ``restore_services.claim_restore`` / ``prepare_restore_resume`` / ``set_stage``  ``supervisor_heartbeat_at`` (and ``completed_at`` when a restore ends)
* ``restore_services._abort_locked``  ``completed_at`` of an aborted restore
* ``space_restore_services.fail`` / ``abort_restore``  ``finished_at`` of a per-space restore
"""
from uuid import uuid4

from datetime import timedelta

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r24b_world_census_D04 import edges, fill, freeze, key, mk_world, reread

LONG = 3650


def restore(stage):
    def build(case, end):
        from apps.backup.models import BackupArchive, RestoreOperation
        archive = fill(BackupArchive, {}, scope="deployment", status="available", expires_at=end + timedelta(days=LONG))
        return fill(RestoreOperation, {}, archive=archive, kind="disaster", stage=stage)
    return build


def _done(row):
    from apps.backup.models import RestoreOperation
    RestoreOperation.objects.filter(pk=row.pk).update(stage="completed")  # one active restore at a time


def _state():
    from apps.backup.models import DeploymentRecoveryState
    DeploymentRecoveryState.objects.update_or_create(pk=1, defaults={"mode": DeploymentRecoveryState.Mode.NORMAL, "active_restore": None})
    return DeploymentRecoveryState.objects.get(pk=1)


def claim(invoke, case, patch):
    end, probes = edges(case)
    _state()
    for at in probes:
        row = restore("requested")(case, end)
        freeze(patch, at)
        assert invoke(row.pk) is not None, (case.name, at)
        assert reread("apps.backup.models.RestoreOperation", "supervisor_heartbeat_at")(row) == at, (case.name, at)
        _done(row)


def resume(invoke, case, patch):
    end, probes = edges(case)
    _state()
    for at in probes:
        row = restore("preflight")(case, end)
        freeze(patch, at)
        assert invoke(row.pk, "census") is True, (case.name, at)
        assert reread("apps.backup.models.RestoreOperation", "supervisor_heartbeat_at")(row) == at, (case.name, at)
        _done(row)


def stage(invoke, case, patch):
    from apps.backup.models import RestoreOperation as Op
    end, probes = edges(case)
    _state()
    for at in probes:
        row = restore("claimed")(case, end)
        freeze(patch, at)
        invoke(row.pk, Op.Stage.PREFLIGHT)
        assert reread("apps.backup.models.RestoreOperation", "supervisor_heartbeat_at")(row) == at, (case.name, at)
        invoke(row.pk, Op.Stage.FAILED, error="census")
        moved = Op.objects.get(pk=row.pk)
        assert moved.completed_at == at and moved.supervisor_heartbeat_at == at, (case.name, at)
        _done(row)


def abort_locked(invoke, case, patch):
    from apps.backup.models import RestoreOperation as Op
    end, probes = edges(case)
    for at in probes:
        row = restore("quiesced")(case, end)
        freeze(patch, at)
        invoke(row, _state(), "census")
        moved = Op.objects.get(pk=row.pk)
        assert moved.stage == Op.Stage.ABORTED and moved.completed_at == at, (case.name, at)


def space_op(stage_name):
    def build(case, end):
        from apps.backup.models import BackupArchive, MakerspaceRestoreOperation
        world = mk_world(case)
        archive = fill(BackupArchive, world.ctx, scope="makerspace", makerspace=world.space, status="available",
                       expires_at=end + timedelta(days=LONG))
        return fill(MakerspaceRestoreOperation, world.ctx, archive=archive, stage=stage_name)
    return build


def space_fail(invoke, case, patch):
    from apps.backup.models import MakerspaceRestoreOperation as Op
    end, probes = edges(case)
    patch.setattr("apps.backup.space_restore_notifications.notify_outcome", lambda op: None)
    for at in probes:
        row = space_op("staging")(case, end)
        freeze(patch, at)
        assert invoke(row.pk, ("staging",), RuntimeError("census")) is not None, (case.name, at)
        moved = Op.objects.get(pk=row.pk)
        assert moved.stage == Op.Stage.FAILED and moved.finished_at == at, (case.name, at)


def space_abort(invoke, case, patch):
    from apps.accounts.models import User
    end, probes = edges(case)
    actor = User.objects.create_superuser(username="r24b-sp-" + uuid4().hex[:8], password=None)
    for at in probes:
        row = space_op("requested")(case, end)
        freeze(patch, at)
        invoke(actor, row)
        assert reread("apps.backup.models.MakerspaceRestoreOperation", "finished_at")(row) == at, (case.name, at)


_RS, _SRS = "backup.restore_services", "backup.space_restore_services"
CASES = {
    key(_RS, "claim_restore"): callable_case(key(_RS, "claim_restore"), claim),
    key(_RS, "prepare_restore_resume"): callable_case(key(_RS, "prepare_restore_resume"), resume),
    key(_RS, "set_stage"): callable_case(key(_RS, "set_stage"), stage),
    key(_RS, "_abort_locked"): callable_case(key(_RS, "_abort_locked"), abort_locked),
    key(_SRS, "fail"): callable_case(key(_SRS, "fail"), space_fail),
    key(_SRS, "abort_restore"): callable_case(key(_SRS, "abort_restore"), space_abort),
}
DATABASE_CASES = set(CASES)

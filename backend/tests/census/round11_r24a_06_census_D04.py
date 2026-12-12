"""Round 24A shard 06 (decisions 627, 760, 898): saved-details worker sweep and resume copy deadline.

* ``tasks.process_saved_details``  the sweep selects asset owners with ``next_cleanup_at <= now`` and object-cleanup receipts with ``next_attempt_at <= now`` (both INCLUSIVE); the real
                                   selection queries run, the per-row workers are recorded instead of executed (their own clock rules are proved in shard 02)
* ``resume_copy.prepare_saved_resume_copy``  the private stream deadline is ``now + 2 minutes`` ELAPSED
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, stamp
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.round11_r24a_world_census_D04 import sd_asset, sd_owner
from tests.census.scenarios_census_D04 import key


def sweep(invoke, case, patch):
    from apps.accounts.saved_details import tasks
    from apps.accounts.saved_details.models import SavedDetailsObjectCleanup
    end = case.bounds[1]
    owners, receipts = [], []
    patch.setattr(tasks, "expire_exports", lambda: None)
    patch.setattr(tasks, "expire_intents_and_receipts", lambda: None)
    patch.setattr(tasks, "retire_unreferenced_resumes", lambda user_id: owners.append(user_id))
    patch.setattr(tasks, "run_object_cleanup", lambda pk: receipts.append(pk))
    for at, due in ((end - EDGE, False), (end, True)):
        owner = sd_owner(patch)
        asset = sd_asset(owner, patch, state="ready")
        stamp(asset, next_cleanup_at=end)
        receipt = fill(SavedDetailsObjectCleanup, object_keys=["k-" + uuid4().hex], next_attempt_at=end)
        owners.clear()
        receipts.clear()
        freeze(patch, at)
        invoke()
        assert (owner.pk in owners) is due and (receipt.pk in receipts) is due, (case.name, at)  # inclusive: due AT the instant


def resume_copy(invoke, case, patch):
    from apps.accounts.saved_details import resume_copy as module
    seen = []
    patch.setattr(module.storage, "bucket", lambda: "bucket")
    patch.setattr(module, "stream_private", lambda **kw: seen.append(kw["not_after"]) or iter(()))
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        owner = sd_owner(patch)
        asset = sd_asset(owner, patch, state="ready", sha256="a" * 64)
        freeze(patch, at)
        invoke(actor_id=owner.pk, asset_id=asset.pk, sha256="a" * 64)
        assert seen[-1] == at + timedelta(minutes=2), (case.name, at)  # elapsed minutes


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((
    _case("accounts.saved_details.tasks", "process_saved_details", sweep),
    _case("accounts.saved_details.resume_copy", "prepare_saved_resume_copy", resume_copy),
))
DATABASE_CASES = set(CASES)

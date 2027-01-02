"""Round 23 shard 16 (decisions 627, 760): queued staged-form activation on ``round11_r23_world_stage.stage_world`` (New York space, real definition + ``StageActivationJob`` row).

* ``stage_workflow.process_activation_locked``  a pending job whose reviewed deadline is ``<= now`` is CANCELLED (its deadline is no longer in the future); one microsecond earlier it activates
  the participant with exactly that deadline (``opens_at = now``, ``effective_due_at = job deadline``) and completes
"""
from uuid import uuid4

from tests.census.round11_r23_world_stage_census_D04 import DAY, freeze, outer, probes, stage_world
from tests.census.scenarios_census_D04 import key



def process(scenario, patch):
    from tests.events.staged_forms.conftest import definition
    from apps.events.staged_forms.response_models import StageFormAssignment
    from apps.events.staged_forms.stage_workflow import process_activation_locked
    from apps.events.staged_forms.work_models import StageActivationJob
    w = stage_world(scenario, patch)
    with outer(w) as (event, locks):
        for at, cancelled in zip(probes(scenario)[1], (False, True, True), strict=True):
            row = definition(w.env, key="j" + uuid4().hex[:10], opening_mode="absolute", opens_at=w.end - 30 * DAY,
                             due_mode="absolute", due_after_seconds=None, due_at=w.end + 30 * DAY)
            job = StageActivationJob.objects.create(event=event, stage_form=row, actor=w.manager, operation_id=uuid4(), command_digest="c" * 64,
                participant_ids=[w.owner.pk], effective_due_at=w.end, pinned_form_revision=row.current_revision)
            freeze(patch, at)
            process_activation_locked(job_id=job.pk, event=event, locks=locks, limit=10)
            job.refresh_from_db()
            assert job.state == ("cancelled" if cancelled else "completed"), (scenario.name, at, job.state)
            made = StageFormAssignment.objects.filter(stage_form=row, owner_member_id=w.owner.pk).first()
            if cancelled:
                assert made is None, (scenario.name, at)
            else:
                assert (made.opens_at, made.effective_due_at) == (at, w.end), (scenario.name, at, made.opens_at, made.effective_due_at)


CASES = {key("events.staged_forms.stage_workflow", "process_activation_locked"): process}
DATABASE_CASES = set(CASES)

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/events/staged_forms/stage_workflow.py::process_activation_locked",  # activation_runs.process_activation_locked
)}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)

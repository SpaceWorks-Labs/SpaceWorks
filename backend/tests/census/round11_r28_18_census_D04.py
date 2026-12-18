"""Round 28 shard 18 (decisions 627, 760): hackathon admission stages on the r17 admission world (``tests/events/programme/admission/test_support`` doubles + the ``tests/l21a_local/test_stages`` helpers), New York space.

* ``hackathons.admission_stages.set_panel``       a reviewer dropped from the panel is stamped ``removed_at = now`` (the instant of the change, kept as history), the others stay live
* ``hackathons.admission_stage_assign.apply``     applying a reviewer plan stamps the stage ``assigned_at = now`` (one stage per probe clock)
"""
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r17_world_census_D04 import admission_world
from tests.census.round11_r23_world_census_D04 import DAY, cmd, freeze, probes
from tests.census.scenarios_census_D04 import key

CRITERIA = [{"key": "fit", "label": "Fit"}, {"key": "skill", "label": "Skill"}]
_H = "events.hackathons."


def _world(case, patch):
    from apps.events.hackathons import admission_stage_flow, admission_stages
    w = admission_world(case, patch)
    for module in (admission_stages, admission_stage_flow):
        patch.setattr(module, "feature_enabled", lambda *args: True)
    patch.setattr("apps.events.hackathons.admission_stage_review.require_feature", lambda event: None)
    w.config.review_mode = "batch"
    w.config.save()
    return w


def _stage(w, **values):
    from apps.events.hackathons import admission_stages
    return admission_stages.create(event_id=w.event.pk, actor=w.owner, data=cmd(0, name="Screen", criteria=CRITERIA, **values))


def _reviewer(world, name):
    from tests.accounts.account_factories import make_membership
    from tests.events.ticketing_helpers import account

    person = account(name)
    make_membership(person, world.space)
    return person


def set_panel(invoke, case, patch):
    from apps.events.hackathons.admission_stage_models import AdmissionStage, AdmissionStageReviewer
    w = _world(case, patch)
    people = [_reviewer(w, "panel-" + str(index) + "-" + case.name) for index in range(4)]
    stage = _stage(w)
    keep = people
    freeze(patch, case.bounds[1] - 30 * DAY)
    invoke(event_id=w.event.pk, stage_id=stage.pk, actor=w.owner, data=cmd(AdmissionStage.objects.get(pk=stage.pk).version, reviewer_ids=[p.pk for p in keep]))
    for at in probes(case)[1]:
        dropped, keep = keep[-1], keep[:-1]
        freeze(patch, at)
        invoke(event_id=w.event.pk, stage_id=stage.pk, actor=w.owner, data=cmd(AdmissionStage.objects.get(pk=stage.pk).version, reviewer_ids=[p.pk for p in keep]))
        row = AdmissionStageReviewer.objects.get(stage_id=stage.pk, reviewer_id=dropped.pk)
        assert row.removed_at == at, (case.name, at)
        assert not AdmissionStageReviewer.objects.filter(stage_id=stage.pk, reviewer_id__in=[p.pk for p in keep], removed_at__isnull=False).exists(), (case.name, at)


def apply(invoke, case, patch):
    from apps.events.hackathons import admission_stage_assign as assign, admission_stages
    from apps.events.hackathons.admission_stage_models import AdmissionStage
    from tests.events.programme.admission.test_support import submitted
    for at in probes(case)[1]:
        w = _world(case, patch)  # a fresh event per probe: an application stands in the event's first stage until it enters another
        stage = _stage(w, reviews_per_application=1, assignment_strategy="random")
        reviewer = _reviewer(w, "rev-" + uuid4().hex[:10])
        stage.refresh_from_db()
        admission_stages.set_panel(event_id=w.event.pk, stage_id=stage.pk, actor=w.owner, data=cmd(stage.version, reviewer_ids=[reviewer.pk]))
        submitted(w, w.new_member(), state="submitted")
        stage = AdmissionStage.objects.get(pk=stage.pk)
        plan = assign.preview(event=w.event, stage=stage, seed="s1", strategy="random")
        freeze(patch, at)
        _, created = invoke(event_id=w.event.pk, stage_id=stage.pk, actor=w.owner, data=cmd(0, seed="s1", strategy=plan["strategy"], fingerprint=plan["fingerprint"]))
        assert created >= 1 and AdmissionStage.objects.get(pk=stage.pk).assigned_at == at, (case.name, at)


def _k(module, name):
    return key(_H + module, name)


CASES = {_k("admission_stages", "set_panel"): callable_case(_k("admission_stages", "set_panel"), set_panel),
         _k("admission_stage_assign", "apply"): callable_case(_k("admission_stage_assign", "apply"), apply)}
DATABASE_CASES = set(CASES)

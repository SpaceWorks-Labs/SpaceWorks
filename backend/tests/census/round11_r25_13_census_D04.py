"""Round 25 shard 13 (decisions 627, 760): the staged-forms owner projection on ``round11_r23_world_stage.stage_world`` (New York space, real ``activate_locked`` rows and responses).

* ``staged_forms.projections.detail``  the owner may save / upload / submit only while ``opens_at <= now < effective_due_at`` (closed AT the due instant); ``answer_review.locked`` flips at the same instant
"""
from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r23_world_stage_census_D04 import DAY, assign, freeze, outer, probes, stage_world
from tests.census.scenarios_census_D04 import EDGE, key

_S = "events.staged_forms."


def detail(invoke, case, patch):
    from apps.events.staged_forms.response_models import StageFormResponse
    w = stage_world(case, patch)
    with outer(w) as (event, locks):
        row = assign(w, locks, w.end - DAY, w.end)
        response = StageFormResponse.objects.select_related("event", "assignment").get(assignment=row)
        for at, open_ in zip(probes(case)[1], (True, False, False), strict=True):
            freeze(patch, at)
            response = StageFormResponse.objects.select_related("event", "assignment").get(pk=response.pk)
            got = invoke(actor=w.owner, response=response, owner=True)
            assert (("save" in got["allowed_actions"]) and ("upload" in got["allowed_actions"])) is open_, (case.name, at, got["allowed_actions"])
        early = assign(w, locks, w.end, w.end + DAY, state="scheduled")
        pending = StageFormResponse.objects.select_related("event", "assignment").get(assignment=early)
        freeze(patch, w.end - EDGE)
        assert invoke(actor=w.owner, response=pending, owner=True)["allowed_actions"] == [], case.name  # not opened yet
        freeze(patch, w.end)
        pending = StageFormResponse.objects.select_related("event", "assignment").get(pk=pending.pk)
        assert "save" in invoke(actor=w.owner, response=pending, owner=True)["allowed_actions"], case.name


CASES = {key(_S + "projections", "detail"): callable_case(key(_S + "projections", "detail"), detail)}
DATABASE_CASES = set(CASES)

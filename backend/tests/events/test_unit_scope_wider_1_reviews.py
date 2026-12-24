"""unit-scope-wider-1 F10 (decisions 2219, 2303): an assignment does not widen a stage reviewer's unit limit."""
from types import SimpleNamespace

import pytest
from django.http import Http404
from rest_framework.exceptions import NotFound

from apps.events import unit_scope
from apps.events.hackathons import admission_stage_assign as assign
from apps.events.hackathons import admission_stage_review as review
from apps.events.hackathons.admission_stage_models import AdmissionStage, AdmissionStageAssignment
from tests.events.programme.admission.test_support import submitted, world  # noqa: F401
from tests.events.ticketing_helpers import account
from tests.l21a_local.test_stages import make_stage, open_stage, panel, staged  # noqa: F401


def limit(monkeypatch, reviewer_id, member_ids):
    """Confine one reviewer to these members, as a unit limit does."""
    def allowed(actor, makerspace_id):
        return set(member_ids) if actor.pk == reviewer_id else None

    monkeypatch.setattr(assign, "allowed_ids", allowed)
    monkeypatch.setattr(unit_scope, "allowed_ids", allowed)
    monkeypatch.setattr(unit_scope, "narrow", lambda rows, actor, space, lookup: rows if allowed(
        actor, space) is None else rows.filter(**{f"{lookup}__in": allowed(actor, space)}))


def test_the_planner_rules_out_applications_outside_a_reviewers_unit(monkeypatch):
    limit(monkeypatch, 7, {20})
    stage = SimpleNamespace(event=SimpleNamespace(makerspace_id=9))
    applications = [SimpleNamespace(pk=1, member_id=20), SimpleNamespace(pk=2, member_id=30)]
    reviewers = [SimpleNamespace(pk=7), SimpleNamespace(pk=8)]
    assert assign.outside_pairs(stage, applications, reviewers) == {(2, 7)}


@pytest.mark.django_db
@pytest.mark.parametrize("strategy", ["random", "balanced"])
def test_the_plan_gives_an_outside_application_to_another_panellist(staged, monkeypatch, strategy):  # noqa: F811
    near, far = submitted(staged, state="submitted"), submitted(staged, staged.other, state="submitted")
    limited, whole = account("wider-1-limited"), account("wider-1-whole")
    limit(monkeypatch, limited.pk, {near.member_id})
    stage = make_stage(staged, reviews_per_application=1)
    panel(staged, stage, limited, whole)
    stage.refresh_from_db()
    # An older assignment the limited reviewer can no longer open does not count as covered.
    AdmissionStageAssignment.objects.create(stage=stage, application=far, reviewer=limited, plan_fingerprint="0" * 64)
    pairs = assign.preview(event=staged.event, stage=stage, seed="s", strategy=strategy)["pairs"]
    assert {"application_id": far.pk, "reviewer_id": whole.pk} in pairs
    assert {"application_id": far.pk, "reviewer_id": limited.pk} not in pairs


@pytest.mark.django_db
def test_a_limited_reviewer_neither_reads_nor_scores_an_outside_application(staged, monkeypatch):  # noqa: F811
    near, far = submitted(staged, state="submitted"), submitted(staged, staged.other, state="submitted")
    limited = account("wider-1-reader")
    stage = make_stage(staged, reviews_per_application=1)
    panel(staged, stage, limited)
    stage = open_stage(staged, AdmissionStage.objects.get(pk=stage.pk))
    rows = {app.pk: AdmissionStageAssignment.objects.create(
        stage=stage, application=app, reviewer=limited, plan_fingerprint="0" * 64) for app in (near, far)}
    limit(monkeypatch, limited.pk, {near.member_id})
    assert [row["application"]["id"] for row in review.assignments_for(limited, stage)] == [near.pk]
    scores = {"scores": {"fit": 5, "skill": 5}}
    with pytest.raises((Http404, NotFound)):
        review.submit(actor=limited, stage_id=stage.pk, assignment_id=rows[far.pk].pk, data=scores)
    rows[far.pk].refresh_from_db()
    assert rows[far.pk].state == "assigned"
    assert review.submit(actor=limited, stage_id=stage.pk, assignment_id=rows[near.pk].pk, data=scores).state == "submitted"

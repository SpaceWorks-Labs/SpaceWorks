"""Key-bearing previews must not silently accept a different canonical command (595.1)."""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.encryption.crypto import PiiKeyUnavailable, is_envelope
from apps.events.judging.calculations import ALGORITHM_VERSION
from apps.events.judging.definitions_workflow import save_definition
from apps.events.judging.models_scoring import JudgingRoundProject
from apps.events.submissions.models_projects import SubmissionSnapshot
from tests.census.adapters.d02_http import request
from tests.census.adapters.d02_workflow_worlds import envelope, submission
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network, replay_world  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.area_audit]
CASES = {
    "apps.events.hackathons.views_decisions.DecisionPreviewView:POST": ("admission",),
    "apps.events.mentoring.views_operations.AssignmentPreviewView:POST": ("mentoring",),
    "apps.events.judging.views_results.ResultsPreview:POST": ("judging",),
}


def _preview(world, kind, transport):
    event, application, team = (world.objects[key] for key in ("event", "application", "team"))
    if kind == "admission":
        name = "events-programme-admin-application-decisions-preview"
        values = envelope(event.version, decisions=[{"application_id": application.pk,
            "expected_version": application.version, "outcome": "offer", "reason_code": "reviewed"}])
        changes = {("decisions", 0, "outcome"): "reject"}
        expected = {"counts": {"offered": 0, "confirmed": 1, "offer_capacity": None,
            "offer_spots_left": None, "hard_spots_left": None},
            "selection": {"selected": [application.pk], "skipped": [], "offer_spots_left": None}}
    elif kind == "mentoring":
        name = "events-programme-admin-mentor-assignments-preview"
        values = envelope(event.version, team_ids=[team.pk], mode="round_robin")
        changes = {"mode": "skill_match", "skill_weights": {"woodwork": 2}}
        expected = {"assignments": [], "unsatisfied_team_ids": [team.pk]}
    else:
        name = "events-programme-admin-results-preview"
        rounds = [save_definition(event.pk, actor=world.actor, kind="judging-rounds",
            data=envelope(key="d02-preview-" + str(n), mode="top3"))["id"] for n in range(2)]
        values, changes = envelope(round_ids=[rounds[0]]), {"round_ids": [rounds[1]]}
        expected = {"event_id": event.pk, "algorithm_version": ALGORITHM_VERSION,
            "rounds": [{"id": rounds[0], "algorithm_version": ALGORITHM_VERSION,
                        "rows": [], "coverage_complete": False}]}
    command = request(world, reverse(name, kwargs={"pk": event.pk}), transport=transport, values=values)
    different = command.changed(changes)
    assert different.prepared.serializer.validated_data != command.prepared.serializer.validated_data
    first = command.send()
    assert (first.status_code, first.data) == (200, expected), first.data
    return command, different, first


@pytest.mark.parametrize("kind", ["admission", "mentoring", "judging"])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_preview_identical_retry_has_the_exact_answer_and_no_additional_effect(replay_world, kind, transport):
    command, _different, first = _preview(replay_world, kind, transport)
    before = command.effects()
    retry = command.send()
    assert (retry.status_code, retry.data) == (200, first.data)
    unchanged(before)
    if kind == "admission":
        application = replay_world.objects["application"]
        application.version += 1
        application.save(update_fields=["version"])
        before = command.effects()
        retry = command.send()
        assert (retry.status_code, retry.data) == (200, first.data)
        unchanged(before)


@pytest.mark.parametrize("kind", ["admission", "mentoring", "judging"])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_preview_changed_intent_under_the_same_key_is_an_exact_conflict(replay_world, kind, transport):
    command, different, first = _preview(replay_world, kind, transport)
    assert first.status_code == 200
    before = command.effects()
    refused = different.send()
    assert (refused.status_code, refused.data.get("code")) == (409, "idempotency_conflict")
    unchanged(before)


def test_results_preview_with_an_encrypted_submission_snapshot(replay_world, monkeypatch):
    submission(replay_world)
    event, snapshot = (replay_world.objects[key] for key in ("event", "snapshot"))
    raw = SubmissionSnapshot.objects.values_list("project", flat=True).get(pk=snapshot.pk)
    assert is_envelope(raw)
    round_id = save_definition(event.pk, actor=replay_world.actor, kind="judging-rounds",
                               data=envelope(key="encrypted-preview", mode="top3"))["id"]
    JudgingRoundProject.objects.create(round_id=round_id, snapshot=snapshot)
    url = reverse("events-programme-admin-results-preview", kwargs={"pk": event.pk})
    command = request(replay_world, url, values=envelope(round_ids=[round_id]))
    first = command.send()
    assert (first.status_code, first.data) == (200, {
        "event_id": event.pk, "algorithm_version": ALGORITHM_VERSION,
        "rounds": [{"id": round_id, "algorithm_version": ALGORITHM_VERSION,
                    "rows": [], "coverage_complete": False}],
    })
    before = command.effects()
    retry = command.send()
    assert (retry.status_code, retry.data) == (200, first.data)
    unchanged(before)

    def broker_unavailable(*args, **kwargs):
        raise PiiKeyUnavailable()

    monkeypatch.setattr("apps.encryption.preparation.prepare_tenants", broker_unavailable)
    before = command.effects()
    retry = command.send()
    assert (retry.status_code, retry.data) == (200, first.data)
    unchanged(before)
    fresh = request(replay_world, url, values=envelope(round_ids=[round_id])).send()
    assert (fresh.status_code, fresh.data.get("code")) == (503, "pii_unavailable")


def test_results_preview_conceals_a_withdrawn_snapshot_before_comparing_intent(replay_world):
    from apps.events.submissions.workflow import command as submission_command
    from tests.census.adapters.d02_judging_world import judging

    judging(replay_world, finalized=False, published=False, round_state="closed")
    event, round_, project, snapshot = (
        replay_world.objects[key] for key in ("event", "round", "submission", "snapshot"))
    url = reverse("events-programme-admin-results-preview", kwargs={"pk": event.pk})
    command = request(replay_world, url, values=envelope(round_ids=[round_.pk]))
    changed = command.changed({"round_ids": [round_.pk + 90_000]})
    first = command.send()
    assert (first.status_code, first.data.get("code")) == (200, None)
    result, = first.data["rounds"][0]["rows"]
    assert (result["snapshot_id"], result["rank"], result["score"]) == (snapshot.pk, 1, "4.00000000")

    project.refresh_from_db()
    withdrawn = submission_command(actor=replay_world.actor, event_id=event.pk, team_id=project.team_id,
        operation_id=str(uuid4()), expected_version=project.version, action="withdraw")
    assert withdrawn["state"] == "withdrawn"
    fresh = request(replay_world, url, values=envelope(round_ids=[round_.pk])).send()
    assert (fresh.status_code, fresh.data.get("code"), fresh.data["rounds"][0]["rows"]) == (200, None, [])

    for retry in (command, changed):
        before = command.effects()
        refused = retry.send()
        assert (refused.status_code, refused.data.get("code")) == (404, "not_found")
        assert "rounds" not in refused.data
        unchanged(before)


def test_mentor_preview_rechecks_team_after_disbanding(replay_world):
    from apps.events.contributions import management_workflow, role_workflow
    from apps.events.hackathons import team_moderation
    from apps.events.mentoring.configuration_workflow import save_profile
    from apps.events.mentoring.models_queue import MentorProfile
    from tests.census.adapters.d02_contribution_world import role_payload
    from tests.events.checkin_helpers import make_member

    world = replay_world
    event, team = (world.objects[key] for key in ("event", "team"))
    event.starts_at = timezone.now() - timedelta(minutes=5)
    event.save(update_fields=["starts_at"])
    mentor = make_member(world.space, "d02-preview-mentor")
    role = management_workflow.save_role(actor=world.actor, event_id=event.pk,
        payload=envelope(member_id=mentor.pk, role="mentor")).row
    role_workflow.edit(actor=mentor, event_id=event.pk, assignment_id=role.pk,
        payload=role_payload(event, role.version), submit=True)
    role.refresh_from_db()
    role_workflow.transition(actor=world.actor, event_id=event.pk, assignment_id=role.pk,
        payload=envelope(role.version), action="approve")
    profile = MentorProfile.objects.get(assignment=role)
    save_profile(actor=world.actor, event_id=event.pk, assignment_id=role.pk, payload=envelope(profile.version,
        availability=[{"starts_at": event.starts_at.isoformat(), "ends_at": event.ends_at.isoformat()}]))
    event.refresh_from_db()
    url = reverse("events-programme-admin-mentor-assignments-preview", kwargs={"pk": event.pk})
    command = request(world, url, values=envelope(event.version, team_ids=[team.pk], mode="round_robin"))
    changed = command.changed({"mode": "skill_match"})
    first = command.send()
    assert (first.status_code, first.data) == (200, {
        "assignments": [{"team_id": team.pk, "mentor_assignment_id": role.pk}], "unsatisfied_team_ids": [],
    })
    type(event).objects.filter(pk=event.pk).update(version=event.version + 1)
    before = command.effects()
    retry = command.send()
    assert (retry.status_code, retry.data) == (200, first.data)
    unchanged(before)

    disbanded = team_moderation.delete(event_id=event.pk, team_id=team.pk, actor=world.actor,
                                      data=envelope(team.version))
    assert disbanded.state == "disbanded"
    before = command.effects()
    refused = command.send()
    assert (refused.status_code, refused.data.get("code")) == (409, "team_ineligible")
    unchanged(before)
    before = command.effects()
    different = changed.send()
    assert (different.status_code, different.data) == (409, refused.data)
    assert different.data.get("code") == "team_ineligible"
    unchanged(before)

"""Retained HTTP commands, real preview fingerprints, and gate-before-replay (517/520)."""
from uuid import uuid4

import pytest
from django.apps import apps
from django.core.cache import cache
from django.urls import reverse

from tests.accounts.account_factories import make_staff
from tests.accounts.superadmin_parity_helpers import bearer
from tests.events.programme.mentoring.helpers import led_team
from tests.events.checkin_helpers import make_member
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot, world

pytestmark = pytest.mark.django_db
P = "events-programme-admin-"
# 506/625 (decision 1224): the team routes are event-ID staff routes, not application routes, so a browser outsider
# and a missing event id both get the uniform surface_policy 403 (surface_policy._conceal_outsider), never an oracle.
EVENT_ID_BROWSER = (403, "permission_denied")


def request(client, name, kwargs, body=None, method="post"):
    cache.clear()
    body = body or {}
    headers = {"HTTP_IDEMPOTENCY_KEY": body["operation_id"]} if "operation_id" in body else {}
    return getattr(client, method)(reverse(P + name, kwargs=kwargs), body, format="json", **headers)


def command(**values):
    return {"operation_id": str(uuid4()), "expected_version": 1, **values}


def outsiders(foreign, native, name, kwargs, body, method="post", browser=(404, "not_found")):
    # 506: event-ID browser staff surfaces give identical missing/foreign refusals.
    # 591(e): the staff APPLICATION routes' browser outsider is the canonical 404 not_found (481/494), exactly.
    # 494: native grants remain bound to their selected tenant, even on replay.
    # 506/625 (decision 1224): event-ID routes pass browser=(403, "permission_denied"), the uniform surface_policy refusal.
    if not native:
        foreign = bearer(foreign.handler._force_user)
    missing = {**kwargs, "pk": 2147483647}
    with no_domain_writes():
        actual = request(foreign, name, kwargs, body, method)
        absent = request(foreign, name, missing, body, method)
    expected = (403, "permission_denied") if native else browser
    assert response_pair(actual) == expected
    assert response_pair(absent) == expected
    if not native:
        assert actual.content == absent.content


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.application_stages", "events.applications"])
def test_stage_panel_preview_apply_replay_retains_rows_and_audits_across_switch(key, native):
    space, client, foreign, rows = world(native)
    stage, event, actor = rows["admission_stage"], rows["event"], rows["role"].member
    reviewer = make_staff(space, username="stage-reviewer-cx11a", access_status="active")
    application = apps.get_model("events", "HackathonApplication").objects.get(event=event, member=rows["membership"].user)
    application.state, application.registration = "submitted", rows["registration"]
    application.save(update_fields=["state", "registration"])
    kwargs = {"pk": event.pk, "stage_id": stage.pk}
    panel = command(reviewer_ids=[reviewer.pk])
    result = request(client, "application-stage-panel", kwargs, panel, "put")
    assert response_pair(result) == (200, None)
    assert (result.data["id"], result.data["version"]) == (stage.pk, 2)
    assert [r["reviewer_id"] for r in result.data["panel"]] == [reviewer.pk]
    preview = {"seed": "cx11a-524", "strategy": "random"}
    before_preview = domain_snapshot()
    result = request(client, "application-stage-assignment-preview", kwargs, preview)
    assert response_pair(result) == (200, None)
    assert domain_snapshot() == before_preview
    assert result.data["pairs"] == [{"application_id": application.pk, "reviewer_id": reviewer.pk}]
    assert result.data["deficits"] == []
    apply = command(expected_version=2, **preview, fingerprint=result.data["fingerprint"])
    result = request(client, "application-stage-assignment-apply", kwargs, apply)
    assert response_pair(result) == (200, None)
    assert (result.data["stage"]["id"], result.data["stage"]["version"], result.data["created"]) == (stage.pk, 3, 1)
    assert list(apps.get_model("events", "AdmissionStageAssignment").objects.filter(stage=stage).values_list(
        "application_id", "reviewer_id", "state", "plan_fingerprint")) == [
        (application.pk, reviewer.pk, "assigned", apply["fingerprint"])]
    assert list(apps.get_model("events", "AdmissionStageReviewer").objects.filter(stage=stage).values_list(
        "reviewer_id", "added_by_id", "removed_at")) == [(reviewer.pk, actor.pk, None)]
    logs = apps.get_model("audit", "AuditLog").objects.filter(makerspace=space, actor=actor, target_id=str(stage.pk),
        action__in=["event.admission_stage.panel_changed", "event.admission_stage.assigned"]).order_by("pk")
    assert list(logs.values_list("action", "meta")) == [
        ("event.admission_stage.panel_changed", {"event_id": event.pk, "stage_id": stage.pk, "position": 1, "added": 1, "removed": 0}),
        ("event.admission_stage.assigned", {"event_id": event.pk, "stage_id": stage.pk, "position": 1,
            "strategy": "random", "fingerprint": apply["fingerprint"], "assignments": 1, "deficits": 0})]
    assert apps.get_model("events", "EventCommandReceipt").objects.filter(event=event, actor=actor,
        operation_uuid__in=[panel["operation_id"], apply["operation_id"]]).count() == 2
    probes = [("application-stage-panel", panel, "put"),
              ("application-stage-assignment-preview", preview, "post"),
              ("application-stage-assignment-apply", apply, "post")]
    before = domain_snapshot()
    for name, body, method in probes:
        outsiders(foreign, native, name, kwargs, body, method)
    field, original = disable(space, key)
    for name, body, method in probes:
        for attempt in (body, {**body, "operation_id": str(uuid4())} if "operation_id" in body else body):
            with no_domain_writes():
                result = request(client, name, kwargs, attempt, method)
            assert response_pair(result) == (404, "module_disabled" if key == "events" else "not_found")
        outsiders(foreign, native, name, kwargs, body, method)
    assert domain_snapshot() == before
    restore(space, field, original)
    for name, body, method in probes:
        result = request(client, name, kwargs, body, method)
        assert response_pair(result) == (200, None)
        if name.endswith("preview"):
            assert (result.data["pairs"], result.data["applications"]) == ([], 1)
        elif name.endswith("apply"):
            assert (result.data["stage"]["version"], result.data["created"]) == (3, 1)
        else:
            assert result.data["version"] == 3
        outsiders(foreign, native, name, kwargs, body, method)
    assert domain_snapshot() == before


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.hackathons", "events.team_moderation"])
def test_team_delete_restore_retains_roster_and_replay_receipts_across_switch(key, native):
    space, client, foreign, rows = world(native)
    member = make_member(space, username="delete-restore-cx11a")
    team = led_team(rows["event"], member, "Delete and restore retained team")
    kwargs = {"pk": rows["event"].pk, "team_id": team.pk}
    delete, undo = command(), command(expected_version=2)
    result = request(client, "team-delete", kwargs, delete)
    assert response_pair(result) == (200, None)
    assert (result.data["id"], result.data["state"], result.data["version"]) == (team.pk, "disbanded", 2)
    team.refresh_from_db()
    assert team.deleted_snapshot == {"leader_id": member.pk, "member_ids": [member.pk]}
    assert list(team.memberships.values_list("member_id", "state")) == [(member.pk, "removed")]
    result = request(client, "team-restore", kwargs, undo)
    assert response_pair(result) == (200, None)
    assert (result.data["id"], result.data["state"], result.data["version"]) == (team.pk, "forming", 3)
    team.refresh_from_db()
    assert (team.deleted_at, team.leader_id) == (None, member.pk)
    assert list(team.memberships.values_list("member_id", "state", "left_at")) == [(member.pk, "active", None)]
    logs = apps.get_model("audit", "AuditLog").objects.filter(makerspace=space, actor=rows["role"].member,
        target_id=str(team.pk), action__in=["event.hackathon.team_deleted", "event.hackathon.team_restored"]).order_by("pk")
    assert list(logs.values_list("action", flat=True)) == ["event.hackathon.team_deleted", "event.hackathon.team_restored"]
    assert apps.get_model("events", "EventCommandReceipt").objects.filter(event=rows["event"],
        operation_uuid__in=[delete["operation_id"], undo["operation_id"]]).count() == 2
    before = domain_snapshot()
    for name, body in (("team-delete", delete), ("team-restore", undo)):
        outsiders(foreign, native, name, kwargs, body, browser=EVENT_ID_BROWSER)
    assert domain_snapshot() == before
    field, original = disable(space, key)
    for name, body in (("team-delete", delete), ("team-restore", undo)):
        for attempt in (body, {**body, "operation_id": str(uuid4()), "expected_version": 3}):
            with no_domain_writes():
                result = request(client, name, kwargs, attempt)
            assert response_pair(result) == (404, "module_disabled" if key == "events" else "not_found")
        outsiders(foreign, native, name, kwargs, body, browser=EVENT_ID_BROWSER)
    assert domain_snapshot() == before
    restore(space, field, original)
    for name, body in (("team-delete", delete), ("team-restore", undo)):
        result = request(client, name, kwargs, body)
        assert response_pair(result) == (200, None)
        assert (result.data["id"], result.data["state"], result.data["version"]) == (team.pk, "forming", 3)
        outsiders(foreign, native, name, kwargs, body, browser=EVENT_ID_BROWSER)
    assert domain_snapshot() == before

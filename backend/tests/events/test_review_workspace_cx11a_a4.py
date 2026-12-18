"""A4 reviewer routes retain immutable review rows and filter the personal stage list."""
import pytest
from django.apps import apps

from tests.events.route_support_cx11a_a4 import audit, event_outsider, exact, off_restore, send
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot, world

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
P = "events-programme-admin-"
# 593/733: a browser caller with no standing in this space (a foreign-space staff member who is not on the panel)
# gets the concealed 404, as does an unknown stage (the view says so); native grants keep their tenant-bound 403.
WEB_CONCEALED = (404, "not_found")


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.application_stages", "events.applications"])
def test_reviewer_submit_and_workspace_keep_exact_assignment_and_immutable_scores(native, key):
    space, client, foreign, rows = world(native)
    stage, actor, event = rows["admission_stage"], rows["role"].member, rows["event"]
    type(stage).objects.filter(pk=stage.pk).update(state="open", criteria=[{"key": "quality", "label": "Quality"}])
    apps.get_model("events", "AdmissionStageReviewer").objects.create(stage=stage, reviewer=actor, added_by=actor)
    app = apps.get_model("events", "HackathonApplication").objects.get(event=event, member=rows["membership"].user)
    assignment = apps.get_model("events", "AdmissionStageAssignment").objects.create(
        stage=stage, application=app, reviewer=actor, plan_fingerprint="a" * 64)
    args = {"pk": event.pk, "stage_id": stage.pk}
    submit_args = {**args, "assignment_id": assignment.pk}
    body = {"scores": {"quality": 4}, "notes": "A4 actual review"}
    submitted = exact(send(client, P + "application-stage-review-submit", submit_args, body))
    assert (submitted["id"], submitted["state"], submitted["scores"]) == (assignment.pk, "submitted", {"quality": 4})
    review = apps.get_model("events", "AdmissionStageReview").objects.get(assignment=assignment)
    assert (review.scores, review.notes) == ({"quality": 4}, "A4 actual review")
    stage.refresh_from_db()
    assert stage.frozen_at is not None
    audit(space, "event.admission_stage.review_submitted", assignment)
    def workspace():
        data = exact(send(client, P + "application-stage-my-reviews", args, method="get"))
        assert data["stage"]["id"] == stage.pk
        assert [(a["id"], a["scores"], a["state"]) for a in data["assignments"]] == [(assignment.pk, {"quality": 4}, "submitted")]
    workspace()
    def outsider():
        event_outsider(foreign, native, P + "application-stage-my-reviews", args, method="get", web_refusal=WEB_CONCEALED)
        event_outsider(foreign, native, P + "application-stage-review-submit", submit_args, body, web_refusal=WEB_CONCEALED)
    # The reviewed row is immutable. Prove a second valid submit after restore
    # by a recusal on another application, rather than overwriting its scores.
    other_application = apps.get_model("events", "HackathonApplication").objects.create(event=event, member=actor)
    second = type(assignment).objects.create(stage=stage, application=other_application, reviewer=actor,
                                             plan_fingerprint="b" * 64)
    def restored():
        data = exact(send(client, P + "application-stage-my-reviews", args, method="get"))
        assert {r["id"] for r in data["assignments"]} == {assignment.pk, second.pk}
        result = exact(send(client, P + "application-stage-review-submit", {**args, "assignment_id": second.pk},
                            {"recusal_code": "self"}))
        assert (result["id"], result["state"]) == (second.pk, "recused")
        audit(space, "event.admission_stage.review_recused", second)
        assert type(review).objects.get(pk=review.pk).scores == {"quality": 4}
    off_restore(space, key, [lambda fresh: send(client, P + "application-stage-my-reviews", args, method="get"),
        lambda fresh: send(client, P + "application-stage-review-submit", {**args, "assignment_id": second.pk},
                           {"recusal_code": "self"})], outsider=outsider, restored=restored)
    # 173/494/524: the cross-event list is web-only; a fixed staff device
    # cannot resolve its makerspace target. Browser callers see a filtered list.
    before = domain_snapshot()
    def my_stages(enabled):
        response = send(client, P + "my-application-reviews", {}, method="get")
        if native:
            exact(response, 403, "permission_denied")
        else:
            assert [s["id"] for s in exact(response)] == ([stage.pk] if enabled else [])
        other = send(foreign, P + "my-application-reviews", {}, method="get")
        if native:
            exact(other, 403, "permission_denied")
        else:
            assert exact(other) == []
    my_stages(True)
    field, original = disable(space, key)
    with no_domain_writes():
        my_stages(False)
    restore(space, field, original)
    my_stages(True)
    assert domain_snapshot() == before


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.hackathons", "events.applications"])
def test_mlh_presets_require_each_admission_alternative_independently(native, key):
    space, client, foreign, rows = world(native)
    if key != "events":
        disable(space, "events.applications" if key == "events.hackathons" else "events.hackathons")
    args, name = {"pk": rows["event"].pk}, P + "hackathon-mlh-presets"
    from apps.forms_schema.mlh_presets import mlh_presets
    expected = mlh_presets()
    assert expected and exact(send(client, name, args, method="get")) == expected
    off_restore(space, key, [lambda fresh: send(client, name, args, method="get")],
        off=(404, "module_disabled" if key == "events" else "not_found"),
        outsider=lambda: event_outsider(foreign, native, name, args, method="get"),
        restored=lambda: same_presets(client, name, args, expected))


def same_presets(client, name, args, expected):
    assert exact(send(client, name, args, method="get")) == expected

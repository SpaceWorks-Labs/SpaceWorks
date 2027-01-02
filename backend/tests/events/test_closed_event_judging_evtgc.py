"""EVT-GAP-C: the judging, results, finalist and options commands on a CLOSED event (cancelled or completed).

Live proofs: `test_judging_lifecycle_switch_cx11a.py`, `test_finalists_options_cx11a_a2.py`. These drive the same
valid bodies after the event is closed. Decided contract (decision 1172): the programme commands go through
`judging.boundary.mutation`, which never reads `Event.status`, so a cancelled or completed event keeps every
judging and results command open and each writes its exact audit row.

Decision 1187 amends one clause: role-derived JUDGE authority lapses on a cancelled event but survives a completed
one (and an ended one) until results are published. The tests below pin that split; the new-contract proofs are in
`test_role_judge_after_event_end_fw7e.py`.
"""
from uuid import uuid4

import pytest
from django.apps import apps
from django.utils import timezone

from tests.accounts.account_factories import make_staff
from tests.events.judging_world_cx11a_a2 import announced_result, assignment, judge_role, open_round
from tests.events.route_helpers_cx11a_a2 import audits, command, model, send, staff_world
from tests.events.test_nested_switch_commands_cx11a import command as v1_command
from tests.events.test_nested_switch_commands_cx11a import request
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_world import world

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
CLOSED = ["cancelled", "completed"]


def close(event, status):
    event.status = status
    event.save(update_fields=["status"])


def _judges(space, event, actor):
    judges = []
    for index in range(3):
        judge = make_staff(space, username=f"evtgc-judge-{index}", access_status="active")
        role = apps.get_model("events", "EventRoleAssignment").objects.create(
            event=event, makerspace=space, member=judge, role="judge", state="approved", approved_by=actor)
        grant = apps.get_model("events", "EventStaffGrant").objects.create(
            event=event, makerspace=space, user=judge, granted_by=actor, permissions=["judge"])
        apps.get_model("events", "EventGrantEntitlement").objects.create(
            event=event, makerspace=space, grant=grant, source_kind="role", role_assignment=role,
            permissions=["judge"], created_by=actor)
        judges.append(role.pk)
    return judges


@pytest.mark.parametrize("status", CLOSED)
def test_round_open_close_finalize_apply_on_a_closed_event_and_judge_assign_follows_decision_1187(status):
    """Decision 1187: judge authority lapses with a cancelled event (assign is 404 `not_found`, nothing written) but
    survives a completed one (assign plans 200). Open, close and finalize stay open either way."""
    space, client, _foreign, rows = world(False)
    event, round_, actor = rows["event"], rows["round"], rows["role"].member
    judges = _judges(space, event, actor)
    close(event, status)
    round_kwargs = {"pk": event.pk, "round_id": round_.pk}
    opened = request(client, "judging-rounds-open", round_kwargs, v1_command(expected_version=1))
    assert response_pair(opened) == (200, None), opened.data
    assert (opened.data["version"], opened.data["state"]) == (2, "open")
    plan = v1_command(expected_version=2, judge_role_assignment_ids=judges, dry_run=True, seed="evtgc")
    planned = request(client, "judging-rounds-assign", round_kwargs, plan)
    if status == "cancelled":
        assert response_pair(planned) == (404, "not_found"), planned.data
    else:
        assert response_pair(planned) == (200, None), planned.data
    assert not apps.get_model("events", "JudgeAssignment").objects.filter(round=round_).exists()
    closed = request(client, "judging-rounds-close", round_kwargs, v1_command(expected_version=2))
    assert (response_pair(closed), closed.data["state"]) == ((200, None), "closed")
    finalized = request(client, "judging-rounds-finalize", round_kwargs, v1_command(
        expected_version=3, coverage_exception_reason="EVTGC staff approved incomplete coverage"))
    assert (response_pair(finalized), finalized.data["state"]) == ((200, None), "finalized")
    actions = ["event.programme.round_open", "event.programme.round_close", "event.programme.round_finalize"]
    assert list(apps.get_model("audit", "AuditLog").objects.filter(
        makerspace=space, actor=actor, action__in=actions).order_by("pk").values_list("action", flat=True)) == actions


@pytest.mark.parametrize("status", CLOSED)
def test_results_finalize_correct_publish_and_preview_apply_on_a_closed_event(status):
    space, client, _foreign, rows = world(False)
    event, round_, actor = rows["event"], rows["round"], rows["role"].member
    judges = _judges(space, event, actor)
    event_kwargs, round_kwargs = {"pk": event.pk}, {"pk": event.pk, "round_id": round_.pk}
    assert response_pair(request(client, "judging-rounds-open", round_kwargs, v1_command(expected_version=1))) == (200, None)
    plan = v1_command(expected_version=2, judge_role_assignment_ids=judges, dry_run=True, seed="evtgc")
    planned = request(client, "judging-rounds-assign", round_kwargs, plan)
    assert response_pair(planned) == (200, None), planned.data
    applied = request(client, "judging-rounds-assign", round_kwargs, {
        **plan, "operation_id": str(uuid4()), "dry_run": False, "plan_fingerprint": planned.data["plan_fingerprint"]})
    assert response_pair(applied) == (200, None), applied.data
    assert response_pair(request(client, "judging-rounds-close", round_kwargs, v1_command(expected_version=3))) == (200, None)
    assert response_pair(request(client, "judging-rounds-finalize", round_kwargs, v1_command(
        expected_version=4, coverage_exception_reason="EVTGC staff approved incomplete coverage"))) == (200, None)
    close(event, status)  # the round is finalized while live; now the event closes
    published = []
    for name, expected, version in (("results-finalize", 0, 1), ("results-correct", 1, 2)):
        body = v1_command(expected_version=expected, round_ids=[round_.pk], awards=[], integrity_reviewed=True)
        if name.endswith("correct"):
            body["reason"] = "EVTGC staff reviewed the correction"
        result = request(client, name, event_kwargs, body)
        assert response_pair(result) == (200, None), result.data
        assert (result.data["version"], result.data["state"]) == (version, "finalized")
        publish = request(client, "results-publish", event_kwargs,
                          v1_command(expected_version=version, result_revision_id=result.data["id"]))
        assert response_pair(publish) == (200, None), publish.data
        published.append(result.data["id"])
    previewed = request(client, "results-preview", event_kwargs, v1_command(expected_version=0, round_ids=[round_.pk]))
    assert response_pair(previewed) == (200, None), previewed.data
    assert apps.get_model("events", "ResultPublicationState").objects.get(
        event=event).current_announcement.result_id == published[-1]
    actions = ["event.programme.results_finalized", "event.programme.results_published",
               "event.programme.results_corrected", "event.programme.results_published"]
    assert list(apps.get_model("audit", "AuditLog").objects.filter(
        makerspace=space, actor=actor, action__in=actions).order_by("pk").values_list("action", flat=True)) == actions


@pytest.mark.parametrize("status", CLOSED)
@pytest.mark.parametrize("operation", ["programme-options", "results-send-email", "results-unpublish"])
def test_options_result_email_and_unpublish_apply_on_a_closed_event(operation, status):
    space, client, _foreign, rows = staff_world(False)
    revision = announced_result(rows)
    actor, event = rows["role"].member, rows["event"]
    close(event, status)
    body = command(0, submission_receipt_email=True) if operation == "programme-options" else command()
    action = {"programme-options": "event.programme_options.updated", "results-send-email": "event.results_email.sent",
              "results-unpublish": "event.programme.results_unpublished"}[operation]
    response = send(client, "admin-" + operation, {"pk": event.pk}, body,
                    "patch" if operation == "programme-options" else "post")
    assert response_pair(response) == (200, None), response.data
    assert audits(space, actor, action).count() == 1
    assert model("EventResultRevision").objects.filter(pk=revision.pk, content_sha256="b" * 64).count() == 1
    if operation == "programme-options":
        options = model("HackathonProgrammeOptions").objects.get(event=event)
        assert (options.version, options.submission_receipt_email) == (1, True)
    elif operation == "results-send-email":
        assert list(model("JudgingNotice").objects.filter(event=event).values_list(
            "kind", "source_id", "revision")) == [("results_published", revision.pk, 1)]
    else:
        pointer = model("ResultPublicationState").objects.get(event=event)
        assert (pointer.version, pointer.current_announcement_id) == (2, None)


def _finalist_world():
    space, client, _foreign, rows = staff_world(False)
    judge = judge_role(rows)
    source = open_round(rows)
    assigned = assignment(rows, source, judge, state="scored")
    model("JudgeScore").objects.create(event=rows["event"], makerspace=space, assignment=assigned,
        criterion_values={"quality": 4}, submitted_at=timezone.now())
    round_kwargs = {"pk": rows["event"].pk, "round_id": source.pk}
    assert response_pair(send(client, "admin-judging-rounds-close", round_kwargs, command())) == (200, None)
    assert response_pair(send(client, "admin-judging-rounds-finalize", round_kwargs,
        command(2, coverage_exception_reason="EVTGC staff approved incomplete coverage"))) == (200, None)
    target = rows["pairwise_round"]
    target.mode = "weighted_1_5"
    target.save(update_fields=["mode"])
    params = {"source_round_id": source.pk, "target_round_id": target.pk, "selection": "top_n", "top_n": 1}
    return space, client, rows, params


@pytest.mark.parametrize("status", CLOSED)
def test_finalists_publish_applies_on_a_closed_event_after_a_live_apply(status):
    space, client, rows, params = _finalist_world()
    kwargs = {"pk": rows["event"].pk}
    preview = send(client, "admin-finalists-preview", kwargs, params, "get")
    assert response_pair(preview) == (200, None), preview.data
    assert [f["snapshot_id"] for f in preview.data["finalists"]] == [rows["snapshot"].pk]
    applied = send(client, "admin-finalists-apply", kwargs, command(fingerprint=preview.data["fingerprint"], **params))
    assert response_pair(applied) == (200, None), applied.data
    advance = model("FinalistAdvance").objects.get(event=rows["event"])
    close(rows["event"], status)
    published = send(client, "admin-finalists-publish", kwargs, command(2, advance_id=advance.pk))
    assert response_pair(published) == (200, None), published.data
    assert list(model("FinalistAnnouncement").objects.filter(advance=advance).values_list(
        "published_by_id", flat=True)) == [rows["role"].member_id]
    assert audits(space, rows["role"].member, "event.judging.finalists_published").count() == 1


def test_finalists_apply_is_refused_on_a_cancelled_event_because_judge_authority_lapsed():
    """Decision 1187: a cancelled event drops role-derived judge authority, so the reviewed scores stop counting: the
    preview is empty and apply is 409 `invalid_transition`. Nothing is written."""
    space, client, rows, params = _finalist_world()
    pk = rows["event"].pk
    live = send(client, "admin-finalists-preview", {"pk": pk}, params, "get")
    assert [f["snapshot_id"] for f in live.data["finalists"]] == [rows["snapshot"].pk]
    close(rows["event"], "cancelled")
    closed_preview = send(client, "admin-finalists-preview", {"pk": pk}, params, "get")
    assert response_pair(closed_preview) == (200, None), closed_preview.data
    assert closed_preview.data["finalists"] == []
    refused = send(client, "admin-finalists-apply", {"pk": pk},
                   command(fingerprint=closed_preview.data["fingerprint"], **params))
    assert response_pair(refused) == (409, "invalid_transition"), refused.data
    assert not model("FinalistAdvance").objects.filter(event=rows["event"]).exists()

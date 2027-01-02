"""Real round/result commands retain revisions, coverage decisions and receipts through off/on."""
from uuid import uuid4

import pytest
from django.apps import apps

from tests.accounts.account_factories import make_staff
from tests.events.test_nested_switch_commands_cx11a import command, outsiders as _outsiders, request
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot, world

pytestmark = pytest.mark.django_db


def outsiders(foreign, native, name, kwargs, body, method="post"):
    """Decision 1224 / 506 / 625: the event-ID judging routes answer a foreign staff user 403 permission_denied,
    and a MISSING event id answers the identical 403, so the refusal is not an existence oracle."""
    _outsiders(foreign, native, name, kwargs, body, method, browser=(403, "permission_denied"))


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.hackathons", "events.applications"])
def test_judging_round_and_result_replays_refuse_off_and_preserve_published_correction(key, native):
    space, client, foreign, rows = world(native)
    original_features = list(space.enabled_features)
    if key in {"events.hackathons", "events.applications"}:
        disable(space, "events.applications" if key.endswith("hackathons") else "events.hackathons")
    event, round_, actor = rows["event"], rows["round"], rows["role"].member
    event_kwargs, round_kwargs = {"pk": event.pk}, {"pk": event.pk, "round_id": round_.pk}
    judges = []
    for index in range(3):
        judge = make_staff(space, username="retained-judge-{}".format(index), access_status="active")
        role = apps.get_model("events", "EventRoleAssignment").objects.create(event=event, makerspace=space,
            member=judge, role="judge", state="approved", approved_by=actor)
        grant = apps.get_model("events", "EventStaffGrant").objects.create(event=event, makerspace=space,
            user=judge, granted_by=actor, permissions=["judge"])
        apps.get_model("events", "EventGrantEntitlement").objects.create(event=event, makerspace=space,
            grant=grant, source_kind="role", role_assignment=role, permissions=["judge"], created_by=actor)
        judges.append(role.pk)
    commands, responses = [], []
    for action, expected, version in (("open", 1, 2), ("close", 3, 4), ("finalize", 4, 5)):
        body = command(expected_version=expected)
        if action == "finalize":
            # The existing full-manager coverage exception is an explicit audited
            # staff decision; no score or completed review is fabricated.
            body["coverage_exception_reason"] = "Staff approved incomplete coverage"
        name = "judging-rounds-" + action
        result = request(client, name, round_kwargs, body)
        assert response_pair(result) == (200, None)
        assert (result.data["id"], result.data["version"], result.data["state"]) == (
            round_.pk, version, {"open": "open", "close": "closed", "finalize": "finalized"}[action])
        commands.append((name, round_kwargs, body))
        responses.append(result.data)
        if action == "open":
            preview = command(expected_version=2, judge_role_assignment_ids=judges, dry_run=True, seed="cx11a-524")
            if key == "events.applications":
                before_assignment = domain_snapshot()
                with no_domain_writes():
                    refused = request(client, "judging-rounds-assign", round_kwargs, preview)
                assert response_pair(refused) == (404, "not_found")
                assert domain_snapshot() == before_assignment
                restore(space, "enabled_features", original_features)
                disable(space, "events.applications")
            planned = request(client, "judging-rounds-assign", round_kwargs, preview)
            assert response_pair(planned) == (200, None)
            pairs = {(row["snapshot_id"], row["judge_role_assignment_id"]) for row in planned.data["pairs"]}
            assert pairs == {(rows["snapshot"].pk, judge) for judge in judges}
            assert planned.data["deficits"] == {}
            assert not apps.get_model("events", "JudgeAssignment").objects.filter(round=round_).exists()
            commands.append(("judging-rounds-assign", round_kwargs, preview))
            responses.append(planned.data)
            apply = {**preview, "operation_id": str(uuid4()), "dry_run": False,
                     "plan_fingerprint": planned.data["plan_fingerprint"]}
            applied = request(client, "judging-rounds-assign", round_kwargs, apply)
            assert response_pair(applied) == (200, None)
            assert applied.data["version"] == 3
            assert {(row["snapshot_id"], row["judge_role_assignment_id"]) for row in applied.data["pairs"]} == pairs
            commands.append(("judging-rounds-assign", round_kwargs, apply))
            responses.append(applied.data)
    round_.refresh_from_db()
    assert (round_.version, round_.state) == (5, "finalized")
    assert list(apps.get_model("events", "JudgingRoundProject").objects.filter(round=round_).values_list(
        "snapshot_id", flat=True)) == [rows["snapshot"].pk]
    assert set(apps.get_model("events", "JudgeAssignment").objects.filter(round=round_).values_list(
        "submission_snapshot_id", "judge_role_assignment_id", "state")) == {
        (rows["snapshot"].pk, judge, "assigned") for judge in judges}
    assert apps.get_model("events", "JudgeAssignment").objects.filter(round=round_).count() == 3
    exception = apps.get_model("events", "JudgingReason").objects.get(pk=round_.coverage_exception_id)
    assert (exception.actor_id, exception.event_id, exception.body) == (
        actor.pk, event.pk, "Staff approved incomplete coverage")
    for name, expected, version in (("results-finalize", 0, 1), ("results-correct", 1, 2)):
        body = command(expected_version=expected, round_ids=[round_.pk], awards=[], integrity_reviewed=True)
        if name.endswith("correct"):
            body["reason"] = "Staff reviewed the correction"
        result = request(client, name, event_kwargs, body)
        assert response_pair(result) == (200, None)
        assert (result.data["event_id"], result.data["version"], result.data["state"]) == (event.pk, version, "finalized")
        commands.append((name, event_kwargs, body))
        responses.append(result.data)
        revision_id = result.data["id"]
        body = command(expected_version=version, result_revision_id=revision_id)
        result = request(client, "results-publish", event_kwargs, body)
        assert response_pair(result) == (200, None)
        commands.append(("results-publish", event_kwargs, body))
        responses.append(result.data)
        assert apps.get_model("events", "ResultPublicationState").objects.get(event=event).current_announcement.result_id == revision_id
    revisions = list(apps.get_model("events", "EventResultRevision").objects.filter(event=event).order_by("version"))
    assert [(r.version, r.correction_of_id, r.created_by_id) for r in revisions] == [
        (1, None, actor.pk), (2, revisions[0].pk, actor.pk)]
    assert apps.get_model("events", "EventResultRound").objects.filter(result__event=event, round=round_).count() == 2
    assert apps.get_model("events", "ResultAnnouncement").objects.filter(event=event, published_by=actor).count() == 2
    actions = ["event.programme.round_open", "event.programme.judges_assigned", "event.programme.assignment_applied",
               "event.programme.round_close", "event.programme.round_finalize",
               "event.programme.results_finalized", "event.programme.results_published",
               "event.programme.results_corrected", "event.programme.results_published"]
    assert list(apps.get_model("audit", "AuditLog").objects.filter(makerspace=space, actor=actor,
        action__in=actions).order_by("pk").values_list("action", flat=True)) == actions
    assert apps.get_model("events", "EventCommandReceipt").objects.filter(event=event, actor=actor,
        operation_uuid__in=[body["operation_id"] for _, _, body in commands]).count() == 9
    receipts = apps.get_model("events", "EventCommandReceipt").objects.order_by("pk")
    receipt_label = receipts.model._meta.label
    preview_body = command(expected_version=0, round_ids=[round_.pk])

    def preview_with_receipt(body):
        before_preview = domain_snapshot()
        prior_receipts = list(receipts.values())
        result = request(client, "results-preview", event_kwargs, body)
        assert response_pair(result) == (200, None)
        assert (result.data["event_id"], [row["id"] for row in result.data["rounds"]]) == (event.pk, [round_.pk])
        saved = receipts.get(event=event, actor=actor, operation_uuid=body["operation_id"])
        assert saved.response_reference == result.data
        assert list(receipts.exclude(pk=saved.pk).values()) == prior_receipts
        after_preview = domain_snapshot()
        assert after_preview.pop(receipt_label)[0] == before_preview.pop(receipt_label)[0] + 1
        assert after_preview == before_preview
        return result.data

    expected_preview = preview_with_receipt(preview_body)
    before = domain_snapshot()
    reads = [("results-preview", event_kwargs, preview_body, "post"),
             ("judging-rounds-progress", round_kwargs, {}, "get")]
    for name, kwargs, body in commands:
        outsiders(foreign, native, name, kwargs, body)
    for name, kwargs, body, method in reads:
        outsiders(foreign, native, name, kwargs, body, method)
    progress = request(client, "judging-rounds-progress", round_kwargs, method="get")
    assert response_pair(progress) == (200, None)
    assert (progress.data["round_id"], progress.data["state"], progress.data["target"]) == (round_.pk, "finalized", 3)
    assert domain_snapshot() == before
    switch_key = "events.hackathons" if key == "events.applications" else key
    field, original = disable(space, switch_key)
    for name, kwargs, body in commands:
        for attempt in (body, {**body, "operation_id": str(uuid4())}):
            with no_domain_writes():
                result = request(client, name, kwargs, attempt)
            assert response_pair(result) == (404, "module_disabled" if key == "events" else "not_found")
        outsiders(foreign, native, name, kwargs, body)
    for name, kwargs, body, method in reads:
        attempts = (body, {**body, "operation_id": str(uuid4())}) if method == "post" else (body,)
        for attempt in attempts:
            with no_domain_writes():
                result = request(client, name, kwargs, attempt, method)
            assert response_pair(result) == (404, "module_disabled" if key == "events" else "not_found")
    assert domain_snapshot() == before
    restore(space, field, original)
    for (name, kwargs, body), expected in zip(commands, responses, strict=True):
        result = request(client, name, kwargs, body)
        assert response_pair(result) == (200, None)
        assert result.data == expected
    for name, kwargs, body, method in reads:
        with no_domain_writes():
            result = request(client, name, kwargs, body, method)
        assert response_pair(result) == (200, None)
        if method == "post":
            assert result.data == expected_preview
    assert domain_snapshot() == before
    preview_with_receipt({**preview_body, "operation_id": str(uuid4())})

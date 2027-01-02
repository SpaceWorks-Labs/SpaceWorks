"""A2 finalists use an actual preview, reviewed source and retained announcements."""
import pytest
from django.utils import timezone

from tests.events.judging_world_cx11a_a2 import announced_result, assignment, judge_role, open_round
from tests.events.route_helpers_cx11a_a2 import (
    admission_alternative, audits, command, cycle, judging_switches, missing_event, model, send, staff_world,
)
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.hackathons", "events.finalists"])
@pytest.mark.parametrize("operation", ["preview", "apply", "publish"])
def test_finalists_preview_apply_publish_keep_reviewed_project_and_fingerprint(operation, key, native):
    space, client, foreign, rows = staff_world(native)
    judge = judge_role(rows)
    source = open_round(rows)
    assigned = assignment(rows, source, judge, state="scored")
    model("JudgeScore").objects.create(event=rows["event"], makerspace=space, assignment=assigned,
        criterion_values={"quality": 4}, submitted_at=timezone.now())
    round_kwargs = {"pk": rows["event"].pk, "round_id": source.pk}
    closed = send(client, "admin-judging-rounds-close", round_kwargs, command())
    assert response_pair(closed) == (200, None)
    finalized = send(client, "admin-judging-rounds-finalize", round_kwargs,
        command(2, coverage_exception_reason="A2 staff approved incomplete coverage"))
    assert response_pair(finalized) == (200, None)
    source.refresh_from_db()
    assert (source.version, source.state, source.coverage_exception.actor_id) == (3, "finalized", rows["role"].member_id)
    target = rows["pairwise_round"]
    target.mode = "weighted_1_5"
    target.save(update_fields=["mode"])
    kwargs = {"pk": rows["event"].pk}
    params = {"source_round_id": source.pk, "target_round_id": target.pk, "selection": "top_n", "top_n": 1}
    before = domain_snapshot()
    preview = send(client, "admin-finalists-preview", kwargs, params, "get")
    assert response_pair(preview) == (200, None)
    assert domain_snapshot() == before
    fingerprint = preview.data["fingerprint"]
    assert len(fingerprint) == 64
    assert preview.data["finalists"] == [{"snapshot_id": rows["snapshot"].pk,
        "title": "Retained snapshot", "source_rank": 1}]
    body = params if operation == "preview" else command(fingerprint=fingerprint, **params)
    if operation == "publish":
        applied = send(client, "admin-finalists-apply", kwargs, body)
        assert response_pair(applied) == (200, None)
        advance = model("FinalistAdvance").objects.get(event=rows["event"])
        body = command(2, advance_id=advance.pk)

    def inspect(response):
        if operation != "publish":
            assert response.data["finalists"] == preview.data["finalists"]
            assert response.data["fingerprint"] == fingerprint
        if operation != "preview":
            advance = model("FinalistAdvance").objects.get(event=rows["event"])
            assert (advance.fingerprint, advance.created_by_id, advance.source_round_id, advance.target_round_id) == (
                fingerprint, rows["role"].member_id, source.pk, target.pk)
            assert list(advance.finalists.values_list("snapshot_id", "source_rank")) == [(rows["snapshot"].pk, 1)]
            assert audits(space, rows["role"].member, "event.judging.finalists_advanced").count() == 1
        if operation == "publish":
            assert list(model("FinalistAnnouncement").objects.filter(advance=advance).values_list(
                "published_by_id", flat=True)) == [rows["role"].member_id]
            assert audits(space, rows["role"].member, "event.judging.finalists_published").count() == 1

    cycle(space, client, foreign, "admin-finalists-" + operation, kwargs, body, inspect,
          method="get" if operation == "preview" else "post", switches=judging_switches(key),
          missing_kwargs=missing_event(kwargs))


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.hackathons", "events.applications"])
@pytest.mark.parametrize("operation", ["programme-options", "results-send-email", "results-unpublish"])
def test_options_email_and_unpublish_keep_exact_audit_and_immutable_result(operation, key, native):
    space, client, foreign, rows = staff_world(native)
    admission_alternative(space, key)
    revision = announced_result(rows)
    actor, event = rows["role"].member, rows["event"]
    body = command(0, submission_receipt_email=True) if operation == "programme-options" else command()
    action = {"programme-options": "event.programme_options.updated", "results-send-email": "event.results_email.sent",
              "results-unpublish": "event.programme.results_unpublished"}[operation]

    def inspect(response):
        assert audits(space, actor, action).count() == 1
        assert model("EventResultRevision").objects.filter(pk=revision.pk, content_sha256="b" * 64).count() == 1
        assert model("ResultAnnouncement").objects.filter(event=event, result=revision).count() == 1
        if operation == "programme-options":
            options = model("HackathonProgrammeOptions").objects.get(event=event)
            assert (options.version, options.submission_receipt_email) == (1, True)
        elif operation == "results-send-email":
            assert list(model("JudgingNotice").objects.filter(event=event).values_list(
                "kind", "source_id", "revision")) == [("results_published", revision.pk, 1)]
        else:
            pointer = model("ResultPublicationState").objects.get(event=event)
            assert (pointer.version, pointer.current_announcement_id) == (2, None)

    kwargs = {"pk": event.pk}
    cycle(space, client, foreign, "admin-" + operation, kwargs, body, inspect,
          method="patch" if operation == "programme-options" else "post",
          switches=judging_switches(key), missing_kwargs=missing_event(kwargs))

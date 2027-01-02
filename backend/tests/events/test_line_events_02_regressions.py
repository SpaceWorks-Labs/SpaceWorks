from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIRequestFactory

from apps.audit.models import AuditLog
from apps.card_designs.models import CardApprovalSetting
from apps.events import id_cards_roles, join_followup
from apps.events.contributions import crew_reads
from apps.events.hackathons.team_invitations import invite
from apps.events.hackathons.team_lifecycle import leave
from apps.events.hackathons.views_decisions import DecisionCancelView, DecisionReleaseView
from apps.events.hackathons.views_finder import FinderRows
from apps.events.id_cards_preview import event_card_ids
from apps.events.join_funnel_adapter import first_attendances
from apps.events.judging.assignment_planner import plan_assignments
from apps.events.models import EventCardSettings, EventIdCard
from tests.events.checkin_helpers import make_member
from tests.events.programme.mentoring.helpers import led_team
from tests.events.test_join_funnel_223 import _attended, _world
from tests.events.test_nested_switch_commands_cx11a import command, request, world as staff_world
from tests.events.test_notice_proofs_d15_teams import led, world  # noqa: F401
from tests.events.test_prize_switch_session_order_cx11a import encryption_on
from tests.l3_local.helpers import client, manager
from tests.l3_local.test_event_cards import _event, _registration
from tests.makerspaces.test_guest_passes import _sponsor
from tests.makerspaces.test_membership_j1 import user
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.events.programme.admission.test_support import cmd


@pytest.mark.django_db(transaction=True)
def test_leaving_peer_does_not_replace_current_leader(world):
    team, _, outgoing = led(world)
    third = make_member(world.space, username="retained-leader-candidate")
    team.memberships.create(
        event=world.event, member=third, creator=third, state="active",
        application=world.event.hackathon_applications.create(member=third),
        joined_at=timezone.now() - timedelta(days=1),
    )

    result = leave(event_id=world.event.pk, team_id=team.pk, actor=outgoing.member, data=cmd(team.version))

    assert result.leader_id == world.owner.pk
    assert result.version == team.version + 1
    assert result.memberships.get(member=outgoing.member).state == "left"


@pytest.mark.django_db(transaction=True)
def test_invite_created_after_reopen_uses_new_roster_deadline(world):
    team, _, _ = led(world)
    now = timezone.now()
    world.config.team_lock_at = now - timedelta(minutes=1)
    world.config.save(update_fields=["team_lock_at"])
    team.roster_reopened_until = min(now + timedelta(minutes=30), world.event.ends_at)
    team.save(update_fields=["roster_reopened_until"])

    row, token = invite(event_id=world.event.pk, team_id=team.pk, actor=world.owner, data=cmd(team.version))

    assert token
    assert now < row.expires_at == team.roster_reopened_until


@pytest.mark.django_db
def test_staff_move_cannot_change_a_locked_source_roster():
    space, client_, _, rows = staff_world(False)
    event = rows["event"]
    mover = make_member(space, username="audit-locked-team-mover")
    source = led_team(event, mover, "Audit locked source")
    target = led_team(event, make_member(space, username="audit-locked-team-target"), "Audit target")
    source.state = "locked"
    source.save(update_fields=["state"])

    response = request(client_, "team-move-member", {"pk": event.pk, "team_id": source.pk},
                       command(member_id=mover.pk, to_team_id=target.pk))

    assert response_pair(response) == (409, "team_locked")
    assert source.memberships.filter(member=mover, state="active").exists()
    assert not target.memberships.filter(member=mover).exists()


@pytest.mark.django_db
def test_stage_zero_is_an_ordinary_missing_stage():
    _, client_, _, rows = staff_world(False)
    args = {"pk": rows["event"].pk, "stage_id": 0}
    response = request(client_, "application-stage-assignment-preview", args, {"seed": "audit"})
    missing = request(client_, "application-stage-assignment-preview", {**args, "stage_id": 2147483647},
                      {"seed": "audit"})
    assert response_pair(response) == response_pair(missing) == (404, "not_found")
    assert response.content == missing.content


def test_cancellation_openapi_title_keeps_release_request_and_responses():
    request_ = APIRequestFactory().post("/")
    release = DecisionReleaseView.post.kwargs["schema"]()
    cancel = DecisionCancelView.post.kwargs["schema"]()
    for view, schema in ((DecisionReleaseView, release), (DecisionCancelView, cancel)):
        schema.view, schema.method = view(), request_.method
        schema.view.request, schema.view.kwargs = request_, {}
    assert release.get_summary() == "Release application decisions"
    assert cancel.get_summary() == "Cancel an application decision batch"
    assert release.get_request_serializer() is cancel.get_request_serializer()
    assert release.get_response_serializers() == cancel.get_response_serializers()


class CountedRows(list):
    def count(self):
        return len(self)


def test_finder_slice_returns_rows_across_the_two_sources_and_handles_zero_stop():
    rows = FinderRows(CountedRows(["first team", "second team"]), CountedRows(["person"]))
    assert rows[:0] == []
    assert rows[1:3] == ["second team", "person"]


@pytest.mark.django_db
def test_card_settings_refusal_keeps_the_first_aid_flag_and_audit_unchanged():
    space, event = _event("audit-card-settings")
    response = client(manager(space)).put(
        f"/api/v1/admin/events/{event.pk}/card-settings",
        {"extras_visible_to_organizers": True, "design_approval_required": []}, format="json",
    )

    assert (response.status_code, response.json().get("code")) == (400, None)
    assert "design_approval_required" in response.json()
    assert not EventCardSettings.objects.filter(event=event).exists()
    assert not CardApprovalSetting.objects.filter(event=event).exists()
    assert not AuditLog.objects.filter(makerspace=space, action="event_card.extras_access_changed").exists()


@pytest.mark.django_db
def test_an_explicit_empty_event_card_selection_has_no_targets():
    space, event = _event("audit-event-card-selection")
    person, registration = _registration(space, event)
    card = EventIdCard.objects.create(event=event, makerspace=space, person=person, registration=registration,
                                      printed_name="Card holder", valid_until=event.ends_at)
    assert event_card_ids(event, {"card_ids": []}) == []
    assert event_card_ids(event, {}) == [card.pk]


def test_mentor_card_role_uses_crew_kind_when_the_label_includes_a_custom_title(monkeypatch):
    monkeypatch.setattr(crew_reads, "crew_labels", lambda event, ids: {1: "Mentor - Electronics"})
    monkeypatch.setattr(crew_reads, "crew_kinds", lambda event, ids: {1: "mentor"})
    monkeypatch.setattr(id_cards_roles, "role_badges_enabled", lambda event: False)
    assert id_cards_roles.detect_role(object(), SimpleNamespace(pk=1, member_id=None)) == EventIdCard.Role.MENTOR


@pytest.mark.django_db
def test_existing_members_do_not_consume_the_join_followup_batch(monkeypatch):
    space = _world("audit-followup-eligible")
    existing = _sponsor(space, "audit-followup-member")
    visitor = user("audit-followup-visitor")
    _attended(space, existing)
    monkeypatch.setattr(join_followup, "FOLLOWUP_BATCH_SIZE", 1)
    _attended(space, visitor)
    sent = []
    monkeypatch.setattr(join_followup, "policy_for", lambda space: SimpleNamespace(join_followup_delay_hours=24))
    monkeypatch.setattr(join_followup, "notify_join_followup", lambda row: sent.append(row.member_id))

    assert join_followup._send_for_space(space, timezone.now()) == 1
    assert sent == [visitor.pk]


@pytest.mark.django_db
def test_first_attendance_uses_grouped_tenant_history_and_half_open_window():
    space = _world("audit-first-attendance")
    visitor = user("audit-first-attendance-visitor")
    old = _attended(space, visitor, ended_hours_ago=100)
    recent = _attended(space, visitor, ended_hours_ago=40)
    repeat_visitor = user("audit-first-attendance-repeat")
    first = _attended(space, repeat_visitor, ended_hours_ago=50)
    with CaptureQueriesContext(connection) as queries:
        result = first_attendances(space, first.event.ends_at, recent.event.ends_at)

    assert result == {repeat_visitor.pk: first.event.ends_at}
    assert len(queries) == 1 and "GROUP BY" in queries[0]["sql"]
    assert first_attendances(space, end=old.event.ends_at) == {}


def test_assignment_planner_refuses_boolean_even_beside_equal_integer_id():
    with pytest.raises(ValueError, match="Use positive IDs"):
        plan_assignments([1, True], [2])


def test_pairwise_provider_looks_up_one_judge_across_different_projects(monkeypatch):
    from apps.events.judging import pairwise_projection

    fetched = []
    judge = object()
    monkeypatch.setattr(pairwise_projection, "runtime",
                        lambda: SimpleNamespace(judge=lambda pk: fetched.append(pk) or judge))
    monkeypatch.setattr(pairwise_projection, "eligible", lambda candidate, snapshot, round_: candidate is judge)
    eligible = pairwise_projection._eligibility(object(), {1: object(), 2: object()})
    assert eligible(23, 1) and eligible(23, 2)
    assert fetched == [23]


def test_pairwise_coverage_includes_comparisons_from_an_iterator():
    from apps.events.judging.pairwise_ranking import Comparison, pairwise_results

    rows = pairwise_results([1, 2], iter([Comparison(7, 1, 2)]), {})
    assert [(row["snapshot_id"], row["n"]) for row in rows] == [(1, 1), (2, 1)]


@pytest.mark.django_db
@pytest.mark.parametrize("withdrawal", ["hidden", "unpublished"])
def test_published_choice_omits_a_winner_who_leaves_the_live_gallery(withdrawal):
    from django.urls import reverse
    from rest_framework.test import APIClient

    from tests.events.test_peoples_choice_routes_cx11a_a2 import pc_world

    _, _, _, rows, _, _, entry, _ = pc_world(False, published=True)
    event = rows["event"]
    url = reverse("events-programme-public-peoples-choice", kwargs={"public_token": event.public_token})
    client_ = APIClient()
    visible = client_.get(url)
    assert response_pair(visible) == (200, None)
    assert len(visible.data["award"]["winners"]) == 1

    if withdrawal == "hidden":
        entry.hidden_at = timezone.now()
        entry.save(update_fields=["hidden_at"])
    else:
        entry.publication.active = False
        entry.publication.save(update_fields=["active"])

    public = client_.get(url)
    assert response_pair(public) == (200, None)
    assert public.data["award"]["winners"] == []
    assert public.data["award"]["total_votes"] == 1


@pytest.fixture
def encrypted_pii(transactional_db, settings):
    """Only the test that asks for it runs with encryption on."""
    with encryption_on(settings) as preparation:
        yield preparation


@pytest.mark.django_db(transaction=True)
def test_payout_after_result_correction_clears_the_original_award_claim(encrypted_pii):
    from tests.events.prize_world_cx11a_a2 import paid, prize
    from tests.events.test_prize_paid_claim_retention_r4_cx11a import corrected
    from tests.events.test_prize_switch_session_order_cx11a import prepared_world

    _, _, _, rows = prepared_world(False, encrypted_pii)
    award, _, claim = prize(rows, claim=True)
    new_award = corrected(rows, award)

    assert paid(rows, new_award)["award_id"] == new_award.pk

    raw = type(claim).objects.filter(pk=claim.pk).values("details", "pan", "cleared_at").get()
    assert raw["details"] == ""
    assert raw["pan"]
    assert raw["cleared_at"] is not None

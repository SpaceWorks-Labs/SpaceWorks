"""Regression coverage for event notice and input boundaries."""
from datetime import timedelta
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from django.http import Http404
from django.utils import timezone
from openpyxl import Workbook
from rest_framework.exceptions import ValidationError

from apps.events import event_authority, models, notices_pay_window, notices_r2_l6
from apps.events.contributions.errors import ProgrammeError
from apps.events.judging import finalists, pairwise_workflow
from apps.events.mentoring import chat_alerts, import_parser
from tests.events.programme.admission.test_support import world  # noqa: F401


def test_event_model_barrel_exposes_every_declared_name():
    from apps.events.models_programme import EventCertificateSignatory, EventCertificateSignatoryApproval

    assert not [name for name in models.__all__ if not hasattr(models, name)]
    assert models.EventCertificateSignatory is EventCertificateSignatory
    assert models.EventCertificateSignatoryApproval is EventCertificateSignatoryApproval


def test_disabled_config_rubric_validates_revision_even_without_criteria():
    from apps.events.hackathons.serializers_config import ConfigInput

    valid = {"revision": 1, "criteria": []}
    assert ConfigInput().validate_review_rubric(valid) == valid
    for bad in ({"criteria": []}, {"revision": "1", "criteria": []}, {"revision": 1, "criteria": {}}):
        with pytest.raises(ValidationError) as error:
            ConfigInput().validate_review_rubric(bad)
        # The field adds its own name, so the method answers the bare text and the whole form names it once.
        assert (error.value.status_code, error.value.get_codes()) == (400, ["invalid"])
        form = ConfigInput(data={"operation_id": str(uuid4()), "expected_version": 1, "review_rubric": bad})
        assert not form.is_valid()
        assert {key: [text.code for text in value] for key, value in form.errors.items()} == {"review_rubric": ["invalid"]}


def test_finalist_preview_rejects_the_whole_invalid_manual_selection(monkeypatch):
    from apps.events.judging import feature

    monkeypatch.setattr(event_authority, "get_event", lambda *args, **_more: object())
    monkeypatch.setattr(finalists, "runtime", lambda: SimpleNamespace(require_programme=lambda event: None))
    monkeypatch.setattr(feature, "require_capability", lambda *args: None)

    for ids in ("1,wrong", "1,²"):
        with pytest.raises(ValidationError) as error:
            finalists.preview(1, actor=object(), params={"selection": "manual", "source_round_id": 2,
                                                        "target_round_id": 3, "snapshot_ids": ids})
        assert (error.value.status_code, error.value.get_codes()) == (400, {"snapshot_ids": ["invalid"]})


def test_pairwise_panel_and_fresh_eyes_gate_selection(monkeypatch):
    judge = SimpleNamespace(role_assignment_id=1, member_id=11, event_id=7, active=True, room="")
    excluded = SimpleNamespace(role_assignment_id=2, member_id=12, event_id=7, active=True, room="")
    assignments = Mock()
    assignments.filter.return_value.values_list.return_value = [10]
    round_ = SimpleNamespace(event_id=7, fresh_eyes=True, assignments=assignments)
    snapshots = {pk: SimpleNamespace(team_id=pk, room="") for pk in (10, 20, 30)}
    monkeypatch.setattr(pairwise_workflow, "panel_ids", lambda round_: {1})
    monkeypatch.setattr(pairwise_workflow, "runtime", lambda: SimpleNamespace(judges=lambda event_id: [judge, excluded]))
    monkeypatch.setattr(pairwise_workflow, "prior_reviews", lambda round_: {(11, 20)})
    monkeypatch.setattr(pairwise_workflow, "eligible", lambda *args: True)

    assert pairwise_workflow.actor_judge(SimpleNamespace(pk=11), round_) is judge
    with pytest.raises(Http404):
        pairwise_workflow.actor_judge(SimpleNamespace(pk=12), round_)
    assert pairwise_workflow.candidates(round_, judge, snapshots) == [30]


def test_ranking_response_uses_the_updated_assignment(monkeypatch):
    from contextlib import nullcontext
    from copy import copy

    from apps.events.judging import scoring_workflow as scoring

    event = SimpleNamespace(pk=1)
    actor = SimpleNamespace(pk=2)
    rows = [SimpleNamespace(pk=pk, event_id=1, state="assigned", version=4, submission_snapshot_id=pk,
                            judge_role_assignment_id=2, batch="first", save=Mock()) for pk in range(3, 6)]
    original = copy(rows[0])
    round_ = SimpleNamespace(mode="top3", pk=3, state="open", opens_at=None, closes_at=None, assignments=Mock())
    round_.assignments.select_for_update.return_value.filter.return_value.order_by.return_value = rows
    monkeypatch.setattr(scoring, "mutation", lambda *args, **kwargs: nullcontext((event, None)))
    monkeypatch.setattr(scoring, "command", lambda *args, run, **kwargs: run())
    monkeypatch.setattr(scoring, "validated", lambda serializer, data: data)
    monkeypatch.setattr(scoring, "_locked_assignment", lambda *args: (round_, original))
    monkeypatch.setattr(scoring, "require_assignment", Mock())
    monkeypatch.setattr(scoring, "audit", Mock())
    monkeypatch.setattr(scoring.JudgeRankingBallot.objects, "filter", Mock(**{"return_value.exists.return_value": False}))
    monkeypatch.setattr(scoring.JudgeRankingBallot.objects, "create", Mock(return_value=SimpleNamespace(pk=8)))
    monkeypatch.setattr(scoring.JudgeRankingChoice.objects, "create", Mock())

    result = scoring.rank(1, 3, actor=actor, data={"expected_version": 4, "ordered_top3": [3, 4, 5]})

    assert (result["id"], result["state"], result["version"], result["ballot_id"]) == (3, "scored", 5, 8)


def test_draft_round_does_not_load_projects_or_judges(monkeypatch):
    from apps.events.judging import projections

    providers = Mock()
    monkeypatch.setattr(projections, "runtime", providers)
    round_ = SimpleNamespace(state="draft", configuration={"guidance": "Draft notes"})

    assert projections.round_calculation(round_) == {
        "algorithm_version": projections.ALGORITHM_VERSION, "rows": [], "coverage_complete": False,
    }
    providers.assert_not_called()


def test_workbook_refuses_fractional_team_id():
    workbook = Workbook()
    workbook.active.append(import_parser.HEADERS)
    workbook.active.append([4.5, "12", "An alias"])
    stream = BytesIO()
    workbook.save(stream)
    workbook.close()

    with pytest.raises(ProgrammeError) as error:
        import_parser.parse(stream.getvalue(), filename="teams.xlsx")
    assert (error.value.status_code, error.value.detail["code"]) == (400, "invalid_import")


def test_shared_room_omits_drop_in_display_name(monkeypatch):
    monkeypatch.setattr("apps.integrations.notification_links.local_link", lambda *args: "https://example.test/desk")
    event = SimpleNamespace(pk=1, title="Build day", makerspace=object())
    payload = {"category": "Wiring", "priority": "normal", "team_alias": "Private Display Name"}

    text = chat_alerts.alert_text(event, payload, 1, drop_in=True)

    assert "Private Display Name" not in text
    assert "Wiring" in text
    assert "https://example.test/desk" in text


def test_unavailable_mentor_cannot_block_other_mentors_notifications(monkeypatch):
    from apps.events.mentoring import notifications

    roles = [SimpleNamespace(pk=1, member_id=3, member=object()), SimpleNamespace(pk=2, member_id=4, member=object())]
    query = Mock()
    query.select_related.return_value = roles
    monkeypatch.setattr(notifications.EventRoleAssignment.objects, "filter", lambda **kwargs: query)
    monkeypatch.setattr(notifications.policy, "mentor_for", Mock(side_effect=[Http404(), (object(), object())]))
    monkeypatch.setattr(notifications.policy, "request_eligible", lambda **kwargs: True)
    request = SimpleNamespace(type=SimpleNamespace(skill_tags=[]), exclusive_until=None)

    assert notifications.recipients(request, object()) == (4,)


def test_pay_window_opening_drops_an_inactive_deadline_before_rendering(monkeypatch):
    emit = Mock()
    monkeypatch.setattr(notices_pay_window, "emit", emit)
    event = SimpleNamespace(status="published", title="Build day", makerspace=object())

    for deadline in (None, timezone.now() - timedelta(seconds=1)):
        registration = SimpleNamespace(event=event, status="registered", pay_by=deadline)
        assert notices_pay_window.pay_window_notice.__wrapped__(registration, "pay_window_opened") is None
    emit.assert_not_called()


def test_order_payment_reminder_stops_after_settlement(monkeypatch):
    emit = Mock()
    monkeypatch.setattr(notices_r2_l6, "emit", emit)
    order = SimpleNamespace(status="paid")

    assert notices_r2_l6.order_notice.__wrapped__(order, "order_payment_reminder") is None
    emit.assert_not_called()


def test_malformed_attendee_assignment_key_uses_the_existing_seat_refusal():
    from apps.events.orders_attendees import _assign_attendees
    from apps.events.orders_errors import OrderRefused

    seats = Mock()
    seats.select_for_update.return_value.filter.return_value = []
    order = SimpleNamespace(status="pending", seats=seats)
    with pytest.raises(OrderRefused) as error:
        _assign_attendees(order, member=object(), assignments={"missing": "attendee@example.test"})
    assert (error.value.status_code, error.value.detail["code"]) == (404, "claim_invalid")


def test_join_url_validates_the_port_and_rejects_user_information():
    from apps.events.online_delivery import validate_join_url

    assert validate_join_url("https://example.test:443/room") == "https://example.test:443/room"
    for url in ("https://@example.test", "https://example.test:abc", "https://example.test:0"):
        with pytest.raises(ValidationError) as error:
            validate_join_url(url)
        assert (error.value.status_code, error.value.get_codes()) == (400, {"join_url": "invalid"})


def test_projected_roster_actions_match_the_original_and_reopened_cutoffs(monkeypatch):
    from apps.events.hackathons import team_projection
    from apps.events.hackathons.team_workflow import require_forming
    from apps.events.hackathons.admission_errors import ProgrammeError

    now = timezone.now()
    config = SimpleNamespace(team_lock_at=now, team_mode="team_together")
    team = SimpleNamespace(pk=1, event_id=2, version=3, state="forming", name="Team", leader_id=4,
                           memberships=Mock(), seeking_members=False, finder_intro="", skills=[],
                           eligibility_issue="", roster_hash="", roster_reopened_until=None)
    team.memberships.filter.return_value.order_by.return_value = [SimpleNamespace(pk=5, member_id=4, joined_at=now)]
    team.memberships.filter.side_effect = lambda state: [] if state == "requested" else team.memberships.filter.return_value
    monkeypatch.setattr(team_projection, "profile", lambda *args: None)
    monkeypatch.setattr(team_projection, "moderation_actions", lambda *args, **kwargs: [])
    actor = SimpleNamespace(pk=4)

    assert "invite" not in team_projection.project_team(team, actor=actor, config=config)["allowed_actions"]
    with pytest.raises(ProgrammeError) as error:
        require_forming(config, team, at=now)
    assert (error.value.status_code, error.value.detail["code"]) == (409, "team_locked")

    team.roster_reopened_until = now + timedelta(minutes=5)
    assert "invite" in team_projection.project_team(team, actor=actor, config=config)["allowed_actions"]
    assert require_forming(config, team, at=now) is None


def test_zero_help_expiry_limit_does_no_work(monkeypatch):
    from apps.events.mentoring import help_expiry

    ports = Mock()
    monkeypatch.setattr(help_expiry, "ports", ports)
    assert help_expiry.expire(event_id=1, limit=0) == 0
    ports.assert_not_called()


def test_office_hours_interval_cannot_span_two_availability_windows():
    from apps.events.mentoring.policy import covers_interval, in_windows

    start = timezone.now()
    end = start + timedelta(hours=1)
    windows = [
        {"starts_at": (start - timedelta(minutes=15)).isoformat(),
         "ends_at": (start + timedelta(minutes=15)).isoformat()},
        {"starts_at": (end - timedelta(minutes=10)).isoformat(),
         "ends_at": (end + timedelta(minutes=10)).isoformat()},
    ]
    assert in_windows(windows, start) and in_windows(windows, end)
    assert not covers_interval(windows, start, end)
    assert covers_interval(windows, start, start + timedelta(minutes=15))


def test_only_the_requested_ballot_page_is_projected(monkeypatch):
    from django.test import override_settings
    from rest_framework.request import Request
    from rest_framework.test import APIRequestFactory

    from apps.events.judging import views_peoples_choice as views

    rows = [SimpleNamespace(pk=i, attended=False) for i in range(50)]
    seen = []

    def project(row, **kwargs):
        seen.append(row.pk)
        return {"handle": str(row.pk)}

    monkeypatch.setattr(views.ballots, "listing", lambda *args, **kwargs: (SimpleNamespace(makerspace_id=2), rows, False))
    monkeypatch.setattr(views.ballots, "row_projection", project)
    monkeypatch.setattr(views, "PeoplesChoiceVoteRowRead", lambda values=None, **kwargs: SimpleNamespace(data=values))
    request = Request(APIRequestFactory().get("/vote-log", {"page": 2}))
    request.user = object()

    with override_settings(ALLOWED_HOSTS=["testserver"]):
        response = views.PeoplesChoiceVotes().get(request, 3)

    assert (response.status_code, response.data.get("code")) == (200, None)
    assert response.data["count"] == 50
    assert seen == list(range(24, 48))


def test_ballot_hides_the_public_id_when_gallery_consent_is_gone(monkeypatch):
    from apps.events.judging import peoples_choice_votes as votes

    rows = Mock()
    entry = SimpleNamespace(public_id="no-longer-public")
    rows.order_by.return_value.iterator.return_value = [entry]
    monkeypatch.setattr(votes.GalleryEntry.objects, "select_related", lambda *args: Mock())
    monkeypatch.setattr(votes, "final_stage_entries", lambda *args: rows)
    projection = Mock(side_effect=Http404)
    monkeypatch.setattr(votes, "live_entry", projection)

    assert votes._entry_for_team(SimpleNamespace(pk=1), 2) is None
    projection.assert_called_once_with(entry)


def test_stage_provider_checks_event_scope_before_loading_snapshots(monkeypatch):
    from apps.events.judging.provider_values import ProgrammeValues
    from apps.events.submissions import stage_runtime
    from apps.events.submissions.models_stages import SubmissionStage

    rows = Mock()
    rows.return_value.exists.return_value = False
    load_snapshots = Mock()
    monkeypatch.setattr(SubmissionStage.objects, "filter", rows)
    monkeypatch.setattr(stage_runtime, "stage_snapshot_ids", load_snapshots)

    with pytest.raises(Http404):
        ProgrammeValues().snapshots(event_id=3, stage_id=7)
    rows.assert_called_once_with(pk=7, event_id=3)
    load_snapshots.assert_not_called()


def test_linked_outage_notice_stops_before_booking_reads_if_event_is_cancelled(monkeypatch):
    from apps.bookings.models import Booking
    from apps.events import linked_outage_notices as notices

    event = SimpleNamespace(pk=2, makerspace=object(), makerspace_id=5, status=models.Event.Status.CANCELLED)
    queryset = Mock()
    queryset.filter.return_value.first.return_value = event
    monkeypatch.setattr(models.Event.objects, "select_related", lambda *args: queryset)
    monkeypatch.setattr(notices, "_on", lambda space: True)
    bookings = Mock()
    monkeypatch.setattr(Booking.objects, "select_related", bookings)
    envelope = SimpleNamespace(audience="staff", event=notices.EVENT, source_id=2, makerspace_id=5,
                               context={"event_id": 2, "change": notices.CHANGE, "booking_id": 3})

    assert not notices.staff_eligible(envelope)
    bookings.assert_not_called()


def test_booking_ancestry_applies_tenant_scope_to_each_hop(monkeypatch):
    from apps.bookings.models import Booking
    from apps.events import linked_booking_notices as notices
    from apps.events.models_booking_decision import EventBookingDecision

    decisions = Mock()
    decisions.filter.return_value.first.return_value = None
    monkeypatch.setattr(EventBookingDecision.objects, "select_related", lambda *args: decisions)
    bookings = Mock()
    bookings.return_value.values_list.return_value.first.side_effect = [7, None]
    monkeypatch.setattr(Booking.objects, "filter", bookings)

    assert notices.linked_event(8, 4) is None
    assert [call.kwargs for call in bookings.call_args_list] == [
        {"pk": 8, "space__makerspace_id": 4}, {"pk": 7, "space__makerspace_id": 4},
    ]


def test_superscript_round_filter_has_the_existing_csv_validation_error(monkeypatch):
    from apps.events.judging import views_e_b4

    monkeypatch.setattr(views_e_b4, "admin_event", lambda *args: object())
    monkeypatch.setattr(views_e_b4, "require_capability", lambda *args: None)
    request = SimpleNamespace(query_params={"round": "²"})
    with pytest.raises(ValidationError) as error:
        views_e_b4.ScoresExport().get(request, 7)
    assert (error.value.status_code, error.value.get_codes()) == (400, {"round": "invalid"})


@pytest.mark.django_db(transaction=True)
def test_queued_leadership_notice_requires_live_leader(world):
    from apps.events.hackathons import team_notifications
    from tests.events.test_notice_proofs_d15_teams import led

    # The admission world stands in for the switch; the notice asks the space itself.
    world.space.enabled_features = [*world.space.enabled_features, "events.hackathons"]
    world.space.save(update_fields=["enabled_features"])
    team, _, outgoing = led(world)
    envelope = SimpleNamespace(event="team_leadership_transferred", recipient_id=world.owner.pk,
                               source_id=team.pk, makerspace_id=world.space.pk, context={"event_id": team.event_id})

    assert team_notifications.team_eligible(envelope)
    type(team).objects.filter(pk=team.pk).update(leader_id=outgoing.member_id)
    assert not team_notifications.team_eligible(envelope)


@pytest.mark.django_db
def test_archived_space_default_does_not_allow_event_card_issuance():
    from apps.card_designs import designs, resolution
    from apps.events import id_cards
    from tests.l3_local.helpers import manager
    from tests.l3_local.test_event_cards import _event, _registration

    space, event = _event("audit-archived-event-card-default")
    actor = manager(space)
    _, registration = _registration(space, event)
    design, _ = resolution.get_or_create(space, "event_card", actor=actor)
    designs.publish(actor, design)
    assert id_cards.has_published_design(event)
    type(design).objects.filter(pk=design.pk).update(archived_at=timezone.now())

    assert not id_cards.has_published_design(event)
    assert id_cards.reconcile_event(event.pk) == (0, 0)
    assert not models.EventIdCard.objects.filter(registration=registration).exists()


@pytest.mark.django_db
def test_replied_attendee_does_not_receive_an_already_queued_prompt(monkeypatch):
    from apps.events import notices_r2_l21a
    from apps.makerspaces import platform
    from tests.l3_local.test_event_cards import _event, _registration

    monkeypatch.setattr(platform, "feature_enabled", lambda space, key: key == "events.attendance_confirmation")
    space, event = _event("audit-attendance-prompt")
    member, registration = _registration(space, event)
    reply = models.EventAttendanceReply.objects.create(
        makerspace=space, event=event, registration=registration, asked_at=timezone.now(),
    )
    envelope = SimpleNamespace(context={"reply_id": reply.pk}, source_id=str(reply.pk),
                               recipient_id=member.pk, makerspace_id=space.pk, audience="requester")

    assert notices_r2_l21a.attendance_eligible(envelope)
    models.EventAttendanceReply.objects.filter(pk=reply.pk).update(answer="yes")
    assert not notices_r2_l21a.attendance_eligible(envelope)


@pytest.mark.django_db
def test_mentor_visit_in_one_round_does_not_hide_a_later_expired_lease(settings):
    from uuid import uuid4

    from apps.events.mentoring import analytics
    from apps.events.mentoring.models_rounds import MentorRound, MentorRoundCheckin, MentorRoundLock
    from tests.events.programme.mentoring.helpers import setup_help

    space, event, _, _, roles, team, adapter = setup_help(settings)
    now = timezone.now()
    start = now - timedelta(minutes=20)
    rounds = [MentorRound.objects.create(
        event=event, makerspace=space, index=index, key=f"r{index}", label=f"Round {index}",
        opens_at=start, closes_at=now + timedelta(minutes=5), state="closed",
    ) for index in (1, 2)]
    MentorRoundCheckin.objects.create(event=event, makerspace=space, team=team, mentor=roles[0],
                                     round=rounds[0], started_at=start, submitted_at=now)
    for round_ in rounds:
        MentorRoundLock.objects.create(event=event, makerspace=space, team=team, round=round_, mentor=roles[0],
                                      lease_uuid=uuid4(), expires_at=now, heartbeat_at=start, started_at=start)

    assert analytics.summary(actor=adapter.issuer, event=event)["expired_leases"] == 1


@pytest.mark.django_db(transaction=True)
def test_clone_retains_authored_round_settings_in_a_draft():
    from apps.events.judging.models_definitions import JudgingRound
    from apps.events.services_clone import duplicate_event
    from tests.events.staff_grant_helpers import grant_fixture

    _, actor, _, event, _ = grant_fixture()
    models.HackathonConfig.objects.create(event=event)
    JudgingRound.objects.create(event=event, key="final", mode="pairwise", visibility="all",
                                fresh_eyes=True, share_feedback=True, judge_reminders=True,
                                configuration={"guidance": "Compare practical impact",
                                               "pairwise": {"exploration": 0.3, "seed": "source"}})

    round_ = JudgingRound.objects.get(event=duplicate_event(event, actor=actor))

    assert (round_.state, round_.visibility, round_.fresh_eyes) == ("draft", "all", True)
    assert round_.share_feedback is True and round_.judge_reminders is True
    assert round_.configuration == {"guidance": "Compare practical impact", "pairwise": {"exploration": 0.3}}
    assert not round_.panel_seats.exists()


@pytest.mark.django_db
def test_account_invite_lookup_skips_spent_and_expired_rows_in_the_lock_query(monkeypatch):
    from django.db import connection, transaction
    from django.test.utils import CaptureQueriesContext

    from apps.events import invites
    from tests.l3_local.test_event_cards import _event, _registration

    space, event = _event("audit-account-invitations")
    member, _ = _registration(space, event)
    member.email_verified_at = timezone.now()
    settings = {"event": event, "makerspace": space, "email_digest": invites.code_digest(member.email, "email")}
    models.EventInvite.objects.create(**settings, uses=1)
    models.EventInvite.objects.create(**settings, expires_at=timezone.now())
    usable = models.EventInvite.objects.create(**settings)
    monkeypatch.setattr(invites, "_locked_context", lambda *args: None)
    monkeypatch.setattr(invites, "_audit", lambda *args: None)

    with transaction.atomic(), CaptureQueriesContext(connection) as queries:
        used = invites.resolve_for_account_locked(event, member, actor=member)

    assert used.pk == usable.pk and used.uses == 1
    select = next(query["sql"] for query in queries if "FOR UPDATE" in query["sql"])
    assert "LIMIT 1" in select and "max_uses" in select and "expires_at" in select

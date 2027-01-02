"""A2 seeded signals, reinstate, public prize list and team debt retry."""
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from django.apps import apps
from django.utils import timezone

from tests.events.route_helpers_cx11a_a2 import (
    admission_alternative, audits, command, cycle, judging_switches, missing_event, model, send, staff_world,
)
from tests.modules.switch_matrix_object_helpers import response_pair, rolled_back
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.hackathons", "events.applications"])
def test_judging_signals_projects_a_real_private_nomination_without_scorer_write(key, native):
    space, client, foreign, rows = staff_world(native)
    admission_alternative(space, key)
    nomination = model("MentorNomination").objects.create(event=rows["event"], makerspace=space,
        mentor=rows["role"], team=rows["team"], round=rows["mentor_round"])
    def inspect(response):
        assert response.data["count"] == 1
        assert response.data["results"] == [{"team_id": rows["team"].pk, "team_name": rows["team"].name, "fresh_nominations": 1,
            "repeat_nominations": 0, "final_rating_count": 0, "final_rating_mean": None, "top_two_picks": 0}]
        assert model("MentorNomination").objects.filter(pk=nomination.pk).count() == 1
        assert model("JudgeScore").objects.count() == 0
    kwargs = {"pk": rows["event"].pk}
    cycle(space, client, foreign, "admin-judging-signals", kwargs, {}, inspect, method="get",
          switches=judging_switches(key), missing_kwargs=missing_event(kwargs))


@pytest.mark.parametrize("native", [False, True])
def test_reinstate_keeps_stage_snapshot_and_restores_eligible_work_after_switch(native):
    space, client, foreign, rows = staff_world(native)
    event, project = rows["event"], rows["submission"]
    stage = model("SubmissionStage").objects.create(event=event, position=1, name="A2 retained stage",
        deadline=event.ends_at - timedelta(minutes=10))
    entry = model("SubmissionStageEntry").objects.create(submission=project, stage=stage,
        current_snapshot=rows["snapshot"], submitted_at=timezone.now(), triage="ineligible")
    model("SnapshotStage").objects.create(snapshot=rows["snapshot"], stage=stage)
    project.triage = "ineligible"
    project.save(update_fields=["triage"])
    kwargs = {"pk": event.pk, "submission_id": project.pk}
    body = command(reason="A2 staff reviewed reinstatement", stage_id=stage.pk)
    def inspect(response):
        project.refresh_from_db()
        entry.refresh_from_db()
        assert (project.version, project.triage, project.current_snapshot_id) == (2, "eligible", rows["snapshot"].pk)
        assert (entry.version, entry.triage, entry.current_snapshot_id) == (2, "eligible", rows["snapshot"].pk)
        assert (response.data["id"], response.data["snapshot_id"], response.data["triage"]) == (
            project.pk, rows["snapshot"].pk, "eligible")
        assert audits(space, rows["role"].member, "event.submission_reinstated").count() == 1
    cycle(space, client, foreign, "admin-submissions-reinstate", kwargs, body, inspect,
          switches=judging_switches("events.hackathons", concealed=True), missing_kwargs=missing_event(kwargs))


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.hackathons", "events.applications"])
def test_public_prizes_keeps_exact_saved_amount_and_original_public_token(key, native):
    space, client, foreign, rows = staff_world(native)
    admission_alternative(space, key)
    event = rows["event"]
    event.page_state = "live"
    event.save(update_fields=["page_state"])
    model("HackathonProgrammeOptions").objects.create(event=event, show_prize_amounts=True)
    prize = rows["prize"]
    prize.amount_per_winner = Decimal("10")
    prize.save(update_fields=["amount_per_winner"])
    def inspect(response):
        assert len(response.data) == 1
        assert (response.data[0]["name"], Decimal(str(response.data[0]["amount_per_winner"])),
            response.data[0]["award_count"]) == (prize.name, Decimal("10"), prize.award_count)
    def outsider(response, enabled, refusal):
        # 486: the deliberately public prize catalogue requires no host standing.
        assert response_pair(response) == ((200, None) if enabled else refusal)
        if enabled:
            inspect(response)
    kwargs = {"public_token": event.public_token}
    cycle(space, client, foreign, "public-prizes", kwargs, {}, inspect, method="get",
          switches=judging_switches(key, concealed=True), outsider_inspect=outsider,
          missing_kwargs={"public_token": uuid4()}, foreign_pair=(404, "not_found"))


@pytest.mark.parametrize("native", [False, True])
def test_raise_missing_team_charge_records_one_unclaimed_priced_debt_and_refuses_off(native):
    space, client, foreign, rows = staff_world(native)
    event, actor, team = rows["event"], rows["role"].member, rows["team"]
    model("HackathonProgrammeOptions").objects.create(event=event, team_fee=Decimal("12"))
    team.state = "locked"
    team.save(update_fields=["state"])
    # No payment credentials or rail is needed for a recorded debt (#184).
    disable(space, "payments")
    kwargs = {"pk": event.pk, "team_id": team.pk}
    body = command(0)
    Payment = apps.get_model("payments", "Payment")
    def inspect(response):
        payment = Payment.objects.get(makerspace=space, subject_type="team_registration", subject_id=team.pk)
        assert (payment.member_id, payment.amount, payment.status, payment.provider, response.data["payment_id"]) == (
            team.leader_id, Decimal("12"), "pending", "unclaimed", payment.pk)
        assert payment.pricing_snapshot["total"] == "12.00"
        assert audits(space, actor, "event.team.payment_raised").count() == 1
    cycle(space, client, foreign, "admin-team-charges-raise", kwargs, body, inspect,
          switches=judging_switches("events.paid_teams", "events.hackathons"), missing_kwargs=missing_event(kwargs))
    # Charges are a consumer policy, not a fabricated route gate. The retained
    # debt survives; a second confirmed team cannot acquire a new debt while off.
    from tests.events.checkin_helpers import make_member
    from tests.events.programme.mentoring.helpers import led_team
    other = led_team(event, make_member(space, username="a2-other-team-leader"), "A2 other charge team")
    other.state = "locked"
    other.save(update_fields=["state"])
    policy_kept = domain_snapshot()
    other_kwargs = {"pk": event.pk, "team_id": other.pk}
    for key in ("charges.enabled", "charges.events"):
        field, original = disable(space, key)
        with no_domain_writes():
            off = send(client, "admin-team-charges-raise", other_kwargs, command(0))
        assert response_pair(off) == (404, "not_found")
        assert not Payment.objects.filter(makerspace=space, subject_type="team_registration", subject_id=other.pk).exists()
        assert domain_snapshot() == policy_kept
        restore(space, field, original)
        with rolled_back():
            on = send(client, "admin-team-charges-raise", other_kwargs, command(0))
            assert response_pair(on) == (200, None)
            assert Payment.objects.get(pk=on.data["payment_id"]).amount == Decimal("12")
        assert domain_snapshot() == policy_kept


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("field,key", [("entry_fee", "events.entry_fees"),
    ("team_fee", "events.paid_teams"), ("deposit_amount", "events.deposits")])
def test_options_fee_consumer_refuses_fresh_and_replayed_fee_while_its_capability_is_off(field, key, native):
    space, client, foreign, rows = staff_world(native)
    kwargs, body = {"pk": rows["event"].pk}, command(0, **{field: "7.00"})
    def inspect(response):
        row = model("HackathonProgrammeOptions").objects.get(event=rows["event"])
        assert (getattr(row, field), row.version) == (Decimal("7"), 1)
        assert audits(space, rows["role"].member, "event.programme_options.updated").count() == 1
    cycle(space, client, foreign, "admin-programme-options", kwargs, body, inspect, method="patch",
          switches=((key, (403, "feature_disabled")),), missing_kwargs=missing_event(kwargs))

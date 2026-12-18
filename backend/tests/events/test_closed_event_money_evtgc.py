"""EVT-GAP-C: People's Choice staff commands, deposit settlement and team charges on a CLOSED event.

Live proofs: `test_peoples_choice_routes_cx11a_a2.py`, `test_event_switch_gap_routes_cx11a.py`,
`test_judging_remaining_routes_cx11a_a2.py`. Decided contract (decision 1172): People's Choice staff commands and team charges never read
`Event.status`, so a cancelled or completed event answers as a live one with the exact row, ledger and audit effect. Deposit
settlement reads the END TIME: before the event ends it is refused 409 `event_not_ended`; after it ends (whatever the
status) it settles once and forfeits the unattended deposit.
"""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.apps import apps
from django.utils import timezone

from tests.events.route_helpers_cx11a_a2 import audits, command, model, send, staff_world
from tests.events.test_peoples_choice_routes_cx11a_a2 import pc_world
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
CLOSED = ["cancelled", "completed"]


def close(event, status):
    event.status = status
    event.save(update_fields=["status"])


@pytest.mark.parametrize("status", CLOSED)
@pytest.mark.parametrize("operation", ["publish", "vote-void", "payouts:post"])
def test_peoples_choice_staff_commands_still_apply_on_a_closed_event(operation, status):
    space, client, _foreign, rows, _config, vote, _entry, standing = pc_world(
        False, closed=operation == "publish", published=operation.startswith("payouts"))
    actor, event = rows["role"].member, rows["event"]
    name = operation.partition(":")[0]
    route = "admin-peoples-choice-" + name
    kwargs, body, expected = {"pk": event.pk}, command(), 200
    if name == "vote-void":
        kwargs["handle"] = vote.handle
        body["reason"] = "EVTGC reviewed duplicate identity"
    elif name == "payouts":
        body = command(0, standing_id=standing.pk, method="bank_transfer", reference="EVTGC choice payout",
                       paid_on=timezone.localdate().isoformat(), tds_amount="0")
        expected = 201
    close(event, status)
    response = send(client, route, kwargs, body)
    assert response_pair(response) == (expected, None), response.data
    if name == "publish":
        assert model("PeoplesChoiceResult").objects.get(event=event).published_by_id == actor.pk
        assert audits(space, actor, "event.peoples_choice.published").count() == 1
    elif name == "vote-void":
        vote.refresh_from_db()
        assert vote.voided_by_id == actor.pk and vote.voided_at is not None
        assert audits(space, actor, "event.peoples_choice.vote_voided").count() == 1
    else:
        payout = model("HackathonPrizePayout").objects.get(pk=response.data["id"])
        assert (payout.peoples_choice_standing_id, payout.amount, payout.ledger_entry.kind) == (
            standing.pk, Decimal("10"), "expense")
        assert audits(space, actor, "event.prize.payout_recorded").count() == 1


def _deposit_world(*, ended, status):
    space, client, _foreign, rows = staff_world(False)
    event = rows["event"]
    now = timezone.now()
    event.starts_at, event.ends_at = (now - timedelta(hours=3), now - timedelta(hours=1)) if ended else (
        now + timedelta(hours=1), now + timedelta(hours=3))
    event.status = status
    event.save(update_fields=["starts_at", "ends_at", "status"])
    options = model("HackathonProgrammeOptions").objects.create(event=event, deposit_amount=Decimal("5"))
    from apps.events.judging.deposits import SUBJECT
    registration = rows["registration"]
    apps.get_model("payments", "Payment").objects.create(
        makerspace=space, member=registration.member, subject_type=SUBJECT, subject_id=registration.pk,
        amount=Decimal("5"), currency="usd", provider="unclaimed", created_by=rows["role"].member)
    return space, client, event, options, rows["role"].member


@pytest.mark.parametrize("status", CLOSED)
def test_deposit_settlement_on_an_ended_closed_event_forfeits_the_unattended_deposit(status):
    space, client, event, options, actor = _deposit_world(ended=True, status=status)
    response = send(client, "admin-deposits-settle", {"pk": event.pk}, command(1))
    assert response_pair(response) == (200, None), response.data
    options.refresh_from_db()
    assert options.deposits_settled_at is not None and options.version == 2
    assert [row["outcome"] for row in response.data["rows"]] == ["keep"]
    assert audits(space, actor, "event.deposit.settled").count() == 1
    assert audits(space, actor, "event.deposit.forfeited").count() == 1


def test_deposit_settlement_before_the_event_ends_is_refused_and_writes_nothing():
    space, client, event, options, actor = _deposit_world(ended=False, status="published")
    response = send(client, "admin-deposits-settle", {"pk": event.pk}, command(1))
    assert response_pair(response) == (409, "event_not_ended"), response.data
    options.refresh_from_db()
    assert options.deposits_settled_at is None and options.version == 1
    assert audits(space, actor, "event.deposit.settled").count() == 0


@pytest.mark.parametrize("status", CLOSED)
def test_team_charge_raise_records_debt_only_if_the_closed_event_still_owes_it(status):
    space, client, _foreign, rows = staff_world(False)
    event, actor, team = rows["event"], rows["role"].member, rows["team"]
    model("HackathonProgrammeOptions").objects.create(event=event, team_fee=Decimal("12"))
    team.state = "locked"
    team.save(update_fields=["state"])
    disable(space, "payments")  # a recorded debt needs no rail (#184)
    close(event, status)
    response = send(client, "admin-team-charges-raise", {"pk": event.pk, "team_id": team.pk}, command(0))
    payments = apps.get_model("payments", "Payment").objects.filter(
        makerspace=space, subject_type="team_registration", subject_id=team.pk)
    if status == "cancelled":
        assert response_pair(response) == (404, "not_found"), response.data
        assert not payments.exists()
        assert audits(space, actor, "event.team.payment_raised").count() == 0
        return
    assert response_pair(response) == (200, None), response.data
    payment = payments.get()
    assert (payment.member_id, payment.amount, payment.status, payment.provider) == (
        team.leader_id, Decimal("12"), "pending", "unclaimed")
    assert audits(space, actor, "event.team.payment_raised").count() == 1

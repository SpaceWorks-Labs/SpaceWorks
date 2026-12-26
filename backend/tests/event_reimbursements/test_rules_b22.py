"""backend-B22 F4/F6/F7 rules that need no database."""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from apps.event_reimbursements import programme_workflow, work_items
from apps.event_reimbursements.accepted_policy import claim_due
from apps.event_reimbursements.award_models import GrantAward
from apps.event_reimbursements.receipt_service import set_total_locked
from apps.payments.event_payouts import authority
from apps.payments.event_payouts.errors import PayoutError

START = datetime(2027, 1, 1, tzinfo=UTC)


def test_nobody_decides_for_themselves_even_through_a_merged_account(monkeypatch):
    monkeypatch.setattr(authority, "actor_ids_for", lambda _actor: {4, 9})
    for own in (4, 9):
        with pytest.raises(PayoutError) as refused:
            authority.refuse_own(SimpleNamespace(is_superuser=True), own)
        assert refused.value.status_code == 403 and refused.value.detail["code"] == "self_decision"
    authority.refuse_own(object(), 5)
    authority.refuse_own(object(), None)


def test_resuming_moves_offers_and_unclaimed_awards(monkeypatch):
    event = SimpleNamespace(ends_at=START + timedelta(days=10))
    snapshot = {"claim_due_at": (START + timedelta(days=30)).isoformat()}

    def award(pk, state, accept_days):
        return SimpleNamespace(pk=pk, state=state, due_revision=1, claim_due_at=None, calculation_snapshot=snapshot,
                               accept_by=START + timedelta(days=accept_days), request=SimpleNamespace(event=event),
                               version=1, save=Mock())
    rows = [award(1, "offered", 2), award(2, "offered", 9), award(3, "accepted", 1)]
    found = Mock()
    found.select_related.return_value.filter.return_value.order_by.return_value.iterator.return_value = iter(rows)
    monkeypatch.setattr(GrantAward.objects, "select_for_update", lambda **_kwargs: found, raising=False)
    # The events save helper demands an admission that a module switch does not hold.
    monkeypatch.setattr(programme_workflow, "changed", Mock(side_effect=AssertionError("needs events admission")))
    scheduled = []
    monkeypatch.setattr(work_items, "schedule_award_locked", lambda row: scheduled.append(row.pk))
    programme = SimpleNamespace(claim_due_at=None)

    assert programme_workflow._resume_award_clock(programme, duration=timedelta(days=5)) == [1, 2, 3] == scheduled
    assert rows[0].accept_by == START + timedelta(days=7)
    assert rows[1].accept_by == event.ends_at - timedelta(microseconds=1)  # an offer ends before the event does
    assert rows[2].accept_by == START + timedelta(days=1)
    assert {claim_due(row, programme) for row in rows} == {START + timedelta(days=35)}
    moved = ["claim_due_at", "due_revision", "version"]
    assert [row.save.call_args.kwargs["update_fields"] for row in rows] == [[*moved, "accept_by"]] * 2 + [moved]
    assert [(row.version, row.due_revision) for row in rows] == [(2, 2)] * 3


@pytest.mark.parametrize("shared", [False, True])
def test_a_receipt_total_is_corrected_only_while_unshared(shared):
    allocations = Mock()
    allocations.exclude.return_value.exists.return_value = shared
    use = SimpleNamespace(original_currency="INR", declared_total_minor=99999, allocations=allocations, save=Mock())
    if shared:
        with pytest.raises(PayoutError):
            set_total_locked(use, claim_uuid=uuid4(), currency="INR", total_minor=12000)
        assert use.declared_total_minor == 99999 and not use.save.called
    else:
        set_total_locked(use, claim_uuid=uuid4(), currency="INR", total_minor=12000)
        assert use.declared_total_minor == 12000 and use.save.called


def test_the_award_shows_the_claim_deadline_that_counts():
    """r2 F6: the moved date when a pause moved it, else the accepted one, never the programme's later edit."""
    from apps.event_reimbursements.projections import award_detail

    accepted, moved = START + timedelta(days=30), START + timedelta(days=40)
    programme = SimpleNamespace(claim_due_at=START)
    revisions = SimpleNamespace(order_by=lambda _name: SimpleNamespace(first=lambda: SimpleNamespace(revision=1)))
    row = SimpleNamespace(pk=1, uuid="u", version=1, state="accepted", amount_minor=1, currency="INR", accept_by=START,
                          due_revision=1, revisions=revisions, rule_revision=1, accepted_at=START, reason_code="",
                          calculation_snapshot={"claim_due_at": accepted.isoformat()}, claim_due_at=None)
    assert award_detail(row, programme)["claim_due_at"] == accepted
    row.claim_due_at = moved
    assert award_detail(row, programme)["claim_due_at"] == moved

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
                               accept_by=START + timedelta(days=accept_days), request=SimpleNamespace(event=event))
    rows = [award(1, "offered", 2), award(2, "offered", 9), award(3, "accepted", 1)]
    found = Mock()
    found.select_related.return_value.filter.return_value.order_by.return_value.iterator.return_value = iter(rows)
    monkeypatch.setattr(GrantAward.objects, "select_for_update", lambda **_kwargs: found, raising=False)
    monkeypatch.setattr(programme_workflow, "changed", lambda row, **values: vars(row).update(values))
    scheduled = []
    monkeypatch.setattr(work_items, "schedule_award_locked", lambda row: scheduled.append(row.pk))
    programme = SimpleNamespace(claim_due_at=None)

    assert programme_workflow._resume_award_clock(programme, duration=timedelta(days=5)) == [1, 2, 3] == scheduled
    assert rows[0].accept_by == START + timedelta(days=7)
    assert rows[1].accept_by == event.ends_at - timedelta(microseconds=1)  # an offer ends before the event does
    assert rows[2].accept_by == START + timedelta(days=1)
    assert {claim_due(row, programme) for row in rows} == {START + timedelta(days=35)}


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

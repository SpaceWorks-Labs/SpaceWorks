"""Line-web-02-r3 F13: the payout action names are one published vocabulary, the server's.

DB-free. `allowed_actions` is driven over every branch with stand-ins for the payee, holds,
paid amount and finance permission; the union of what it returns must be exactly
`PAYOUT_ACTIONS`, and that list must equal the JSON fixture the web's vitest reads.
"""
import itertools
import json
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.accounts import rbac
from apps.payments.event_payouts import eligibility_workflow, payee_workflow, queries
from apps.payments.event_payouts.serializers_responses import MaskedPayoutBatchDetail, OwnerPayeeContext

FIXTURE = (Path(__file__).resolve().parents[4] / "frontend" / "src" / "features" / "finance"
           / "eventPayouts" / "payoutActions.json")


class _Rows:
    def __init__(self, present):
        self.present = present

    def exists(self):
        return self.present


def _payee(*, due):
    return SimpleNamespace(state="current", verified_at=timezone.now(), entries=_Rows(False),
                           purge_due_at=None if due is None else timezone.now() + due)


@pytest.fixture
def stand_ins(monkeypatch):
    state = SimpleNamespace(payee=None, holds=False, finance=False)
    monkeypatch.setattr(payee_workflow, "current", lambda obligation, **_: state.payee)
    monkeypatch.setattr(eligibility_workflow, "active_holds", lambda obligation, **_: _Rows(state.holds))
    monkeypatch.setattr(rbac, "can", lambda *args, **kwargs: state.finance)
    return state


def _obligation(state, *, has_entries=True):
    return SimpleNamespace(pk=1, makerspace_id=1, state=state, approved_minor=1000, eligibility_status="eligible",
                           hold_reason_code="", entries=_Rows(has_entries), owner_member_id=None)


def test_allowed_actions_returns_exactly_the_published_vocabulary(stand_ins):
    seen = set()
    payees = (None, _payee(due=None), _payee(due=-timedelta(days=1)), _payee(due=timedelta(days=1)))
    grid = itertools.product(("open", "settled", "cancelled"), (0, 400, 1000), payees, (False, True), (False, True),
                             (False, True))
    for state, paid, payee, holds, finance, owner in grid:
        stand_ins.payee, stand_ins.holds, stand_ins.finance = payee, holds, finance
        seen |= set(queries.allowed_actions(_obligation(state), request=SimpleNamespace(user=object()),
                                            owner=owner, effective_paid=paid))
    assert seen == set(queries.PAYOUT_ACTIONS)
    assert len(queries.PAYOUT_ACTIONS) == len(set(queries.PAYOUT_ACTIONS))


def test_the_web_fixture_is_the_server_vocabulary():
    assert json.loads(FIXTURE.read_text(encoding="utf-8")) == list(queries.PAYOUT_ACTIONS)


def test_owner_may_delete_routing_only_when_the_purge_command_would_accept_it(stand_ins):
    request = SimpleNamespace(user=object())
    stand_ins.payee = _payee(due=-timedelta(days=1))
    assert "payee_delete" in queries.allowed_actions(_obligation("settled"), request=request, owner=True,
                                                     effective_paid=1000)
    # Money still owed on a used revision: the command answers 423 payee_retained_for_unpaid_obligation.
    assert "payee_delete" not in queries.allowed_actions(_obligation("open"), request=request, owner=True,
                                                         effective_paid=400)
    # Retention window still running, or a retention hold: 423 payee_retention_active.
    stand_ins.payee = _payee(due=timedelta(days=1))
    assert "payee_delete" not in queries.allowed_actions(_obligation("settled"), request=request, owner=True,
                                                         effective_paid=1000)
    stand_ins.payee, stand_ins.holds = _payee(due=-timedelta(days=1)), True
    assert "payee_delete" not in queries.allowed_actions(_obligation("settled"), request=request, owner=True,
                                                         effective_paid=1000)


def test_payee_context_and_export_batch_document_their_allowed_actions():
    assert "allowed_actions" in OwnerPayeeContext().fields
    assert "allowed_actions" in MaskedPayoutBatchDetail().fields

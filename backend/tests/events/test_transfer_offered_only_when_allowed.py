"""journeys-leads-2 F5: the ticket says whether it may be passed on, by the checks that decide the offer. No database."""
from types import SimpleNamespace as NS

import pytest

from apps.events import transfers
from apps.events.orders_errors import OrderRefused
from apps.makerspaces.guards import feature_off


def _refusing(exc):
    def check(*args, **kwargs):
        raise exc
    return check


@pytest.mark.parametrize("window, owed, state", [
    (None, None, "allowed"),
    (OrderRefused("transfer_not_allowed", "No."), None, "unavailable"),
    (feature_off("events.transfers", "Off."), None, "unavailable"),
    (None, OrderRefused("payment_settlement_pending", "Pay."), "payment_due"),
    (None, OrderRefused("transfer_not_allowed", "Crew."), "unavailable"),
])
def test_the_ticket_offers_exactly_what_the_offer_would_accept(monkeypatch, window, owed, state):
    monkeypatch.setattr(transfers, "require_transfers", _refusing(window) if window else lambda row: None)
    monkeypatch.setattr(transfers, "require_nothing_owed", _refusing(owed) if owed else lambda row: None)
    assert transfers.transfer_state(NS()) == state


def test_the_ticket_answer_documents_the_field():
    from apps.events.credentials.serializers_ticket import ProgrammeTicketSerializer
    assert set(ProgrammeTicketSerializer().fields["transfer"].choices) == {
        "allowed", "payment_due", "needs_approval", "unavailable"}

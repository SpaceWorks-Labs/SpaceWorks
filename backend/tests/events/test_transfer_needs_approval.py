"""Decision 2361: where staff approve every guest, a ticket cannot be passed on (api-contract-r5 F2). No database."""
from datetime import timedelta
from inspect import unwrap

import pytest
from django.utils import timezone

from apps.events import feature_gates, orders_quote, transfers
from apps.events.models import Event, EventRegistration, EventSalesSettings, EventTicketTransfer
from apps.events.orders_errors import OrderRefused

pytestmark = pytest.mark.area_events


def ticket(*, approval):
    event = Event(pk=4, title="Closed day", status="published", registration_requires_approval=approval,
                  starts_at=timezone.now() + timedelta(days=9))
    return EventRegistration(pk=31, event=event, status="registered", member_id=5)


@pytest.fixture(autouse=True)
def switches(monkeypatch):
    rules = EventSalesSettings(transfers_allowed=True, type_changes_allowed=True, transfer_cutoff_hours=0)
    monkeypatch.setattr(feature_gates, "require_feature", lambda *args: None)
    monkeypatch.setattr(orders_quote, "sales_settings", lambda event: rules)
    monkeypatch.setattr(transfers, "require_nothing_owed", lambda row: None)
    return rules


def test_the_window_is_shut_for_a_transfer_and_open_for_a_change_of_type(switches):
    assert transfers.transfer_window_open(ticket(approval=False), switches) is True
    assert transfers.transfer_window_open(ticket(approval=True), switches) is False
    assert transfers.transfer_window_open(ticket(approval=True), switches, flag="type_changes_allowed") is True


def test_the_refusal_says_why_and_the_ticket_says_so_first(switches):
    with pytest.raises(OrderRefused) as refused:
        transfers.require_transfers(ticket(approval=True))
    assert (refused.value.status_code, refused.value.code, str(refused.value.detail["reason"])) == (
        409, "transfer_not_allowed", "approval_required")
    assert "given back" in str(refused.value.detail["detail"])
    assert transfers.transfer_state(ticket(approval=True)) == "needs_approval"
    assert transfers.transfer_state(ticket(approval=False)) == "allowed"
    switches.transfers_allowed = False  # nobody was promised a transfer: the ticket stays silent
    assert transfers.transfer_state(ticket(approval=True)) == "unavailable"


class Rows:
    """The one locked row a step reads."""
    def __init__(self, row):
        self.row = row

    def select_for_update(self, *args, **kwargs):
        return self

    select_related = select_for_update

    def get(self, **kwargs):
        return self.row


@pytest.mark.parametrize("step", ["offer", "accept"])
def test_both_steps_refuse_also_for_an_offer_made_before_approval_was_switched_on(monkeypatch, step):
    row = ticket(approval=True)
    offer = EventTicketTransfer(pk=9, registration=row, from_member_id=5, status="pending", token_digest="d",
                                expires_at=timezone.now() + timedelta(days=1))
    monkeypatch.setattr(EventRegistration, "objects", Rows(row))
    monkeypatch.setattr(EventTicketTransfer, "objects", Rows(offer))
    holder = type("Holder", (), {"pk": 5, "email": "a@example.com"})()
    with pytest.raises(OrderRefused) as refused:
        if step == "offer":
            unwrap(transfers.offer_transfer_once)(row, actor=holder, to_email="b@example.com")
        else:
            unwrap(transfers._accept)(row, member=holder, actor=holder, transfer_id=9, transfer_token_digest="d")
    assert refused.value.detail["reason"] == "approval_required"
    assert offer.status == "pending"

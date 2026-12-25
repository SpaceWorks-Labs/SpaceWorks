"""screens-05-r2 F3, F4 without a database: the real cancel and link functions over stubbed queries."""
from inspect import unwrap
from types import SimpleNamespace

import pytest

from apps.events import attendance_confirmation, orders_claims, transfer_closing, transfers
from apps.events.credentials import workflow as credentials
from apps.events.models import EventOrderSeat, EventRegistration, EventTicketTransfer
from apps.events.orders_attendees import token_digest
from apps.events.orders_errors import OrderRefused

pytestmark = pytest.mark.area_events
HOLDER, OTHER = SimpleNamespace(pk=7), SimpleNamespace(pk=8)


class Rows:
    """Answers one model's queries from plain objects; it understands the exact filters these functions use."""

    def __init__(self, *rows):
        self.rows = rows

    def select_for_update(self, **_):
        return self

    def select_related(self, *_):
        return self

    def exclude(self, **_):
        return self

    def __iter__(self):
        return iter(self.rows)

    def filter(self, **wanted):
        wanted.pop("expires_at__gt", None)
        return Rows(*[row for row in self.rows if all(self._read(row, key) == value for key, value in wanted.items())])

    @staticmethod
    def _read(row, path):
        for name in path.split("__"):
            row = getattr(row, name)
        return row

    def get(self, pk):
        return self.filter(pk=pk).first()

    def first(self):
        return self.rows[0] if self.rows else None

    def exists(self):
        return bool(self.rows)


def _transfer(status, member=HOLDER, accepted_by=None, saved=None):
    space = SimpleNamespace(pk=3)
    ticket = SimpleNamespace(pk=5, member_id=member.pk, member=member, event=SimpleNamespace(makerspace=space))
    return SimpleNamespace(pk=9, status=status, registration=ticket, token_digest=token_digest("link"), decided_at=None,
                           accepted_by=accepted_by, save=lambda update_fields: saved.append(update_fields))


def _serve(monkeypatch, transfer):
    monkeypatch.setattr(EventTicketTransfer, "objects", Rows(transfer))
    monkeypatch.setattr(EventRegistration, "objects", Rows(transfer.registration))
    logs = []
    monkeypatch.setattr(transfer_closing, "record", lambda actor, action, **values: logs.append((actor, action, values["meta"])))
    return logs


def test_the_holder_cancels_once_and_it_is_logged(monkeypatch):
    saved = []
    waiting = _transfer("pending", saved=saved)
    logs = _serve(monkeypatch, waiting)
    cancel = unwrap(transfers.cancel_transfer)
    assert cancel(waiting.registration, actor=HOLDER) is waiting
    assert waiting.status == "cancelled" and waiting.decided_at and saved == [["status", "decided_at"]]
    assert cancel(waiting.registration, actor=HOLDER) is None  # repeating it changes nothing
    assert logs == [(HOLDER, "event.ticket_transfer_cancelled", {"registration_id": 5, "transfer_id": 9})]


def test_nobody_else_cancels(monkeypatch):
    waiting = _transfer("pending", saved=[])
    logs = _serve(monkeypatch, waiting)
    with pytest.raises(OrderRefused):
        unwrap(transfers.cancel_transfer)(waiting.registration, actor=OTHER)
    assert waiting.status == "pending" and logs == []


def test_a_cancelled_link_says_so_and_an_unknown_one_does_not(monkeypatch):
    _serve(monkeypatch, _transfer("cancelled"))
    with pytest.raises(OrderRefused) as cancelled:
        transfers.open_offer("link", HOLDER)
    assert cancelled.value.detail["reason"] == "cancelled"
    with pytest.raises(OrderRefused) as unknown:
        transfers.open_offer("another", HOLDER)
    assert "reason" not in unknown.value.detail


@pytest.mark.parametrize(("member", "accepted_by", "asks", "answered"), [
    (HOLDER, HOLDER, HOLDER, True), (HOLDER, HOLDER, OTHER, False), (OTHER, HOLDER, HOLDER, False),
], ids=["its taker", "a stranger", "a taker who passed it on"])
def test_an_accepted_link_answers_only_the_person_who_still_holds_the_ticket(monkeypatch, member, accepted_by, asks, answered):
    taken = _transfer("accepted", member=member, accepted_by=accepted_by)
    _serve(monkeypatch, taken)
    if answered:
        assert transfers.open_offer("link", asks) is taken
        assert transfers.accept("link", user=asks) is taken.registration
        return
    with pytest.raises(OrderRefused):
        transfers.open_offer("link", asks)


def test_a_claimed_seat_answers_only_its_taker(monkeypatch):
    seat = SimpleNamespace(status="claimed", claim_token_digest=token_digest("link"), order=SimpleNamespace(status="paid"),
                           registration=SimpleNamespace(member=HOLDER))
    monkeypatch.setattr(EventOrderSeat, "objects", Rows(seat))
    assert orders_claims.open_claim("link", HOLDER) is seat
    assert orders_claims.claim("link", user=HOLDER) is seat.registration
    for token, user in (("link", OTHER), ("another", HOLDER), ("", HOLDER)):
        with pytest.raises(OrderRefused):
            orders_claims.open_claim(token, user)


def _again(monkeypatch, transfer, *ends):
    """The place ends for each reason in `ends`; then the same person takes the same row again."""
    logs = _serve(monkeypatch, transfer)
    monkeypatch.setattr(credentials, "assert_account_fence_held", lambda account_id: None)
    monkeypatch.setattr(credentials, "EventRegistrationCredential", SimpleNamespace(objects=Rows()))
    monkeypatch.setattr(attendance_confirmation, "EventAttendanceReply", SimpleNamespace(objects=SimpleNamespace(
        filter=lambda **_: SimpleNamespace(values=lambda *_: Rows()))))
    for reason in ends:
        credentials.revoke_locked(transfer.registration, actor=OTHER, reason=reason)
    closed_early = transfer.status == "cancelled"
    attendance_confirmation.clear_for_new_place(transfer.registration, actor=HOLDER)
    return closed_early, logs


@pytest.mark.parametrize("ends", [("cancelled",), ("event_cancelled",), ("admission_reopened",), ("staff_rejected",), ()],
                         ids=["cancelled", "event cancelled", "admission reopened", "declined", "ended before the fix"])
def test_an_offer_never_outlives_its_place(monkeypatch, ends):
    """screens-05-r3 F1: the row and its holder are the same after registering again, so the old link must be dead."""
    waiting = _transfer("pending", saved=[])
    closed_early, logs = _again(monkeypatch, waiting, *ends)
    assert closed_early is bool(ends)
    assert [(action, meta) for _actor, action, meta in logs] == [
        ("event.ticket_transfer_cancelled", {"registration_id": 5, "transfer_id": 9})]
    with pytest.raises(OrderRefused) as refused:
        transfers.open_offer("link", OTHER)
    assert refused.value.detail["reason"] == "cancelled"


def test_a_new_code_or_a_lost_card_keeps_the_offer(monkeypatch):
    waiting = _transfer("pending", saved=[])
    _serve(monkeypatch, waiting)
    monkeypatch.setattr(credentials, "assert_account_fence_held", lambda account_id: None)
    monkeypatch.setattr(credentials, "EventRegistrationCredential", SimpleNamespace(objects=Rows()))
    for reason in ("rotated", "expired", "lost_card"):
        credentials.revoke_locked(waiting.registration, actor=HOLDER, reason=reason)
    assert waiting.status == "pending"

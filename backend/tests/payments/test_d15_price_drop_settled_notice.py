"""d15 S2: money owed that staff record as dealt with is told to the member, without claiming it was paid."""
from types import SimpleNamespace
from unittest.mock import Mock

from apps.payments.price_drop import notices


def test_the_member_is_told_the_amount_and_only_what_is_recorded(monkeypatch):
    queued = Mock()
    monkeypatch.setattr(notices, "fanout", queued)
    monkeypatch.setattr(notices, "payment_link", lambda _space: "/pay")
    space = SimpleNamespace(pk=1, name="Rivera Lab")
    payment = SimpleNamespace(pk=7, member_id=8, member=SimpleNamespace(pk=8), makerspace=space)

    notices.notify_settled.__wrapped__(payment, 40, "12.50", "inr")

    sent = queued.call_args.kwargs
    assert sent["owner"] is payment.member and sent["staff"] is False
    text = sent["owner_body"]()["text"]
    assert "12.50 inr" in text and "recorded" in text and "paid" not in text


def test_a_place_without_an_account_has_nobody_to_tell(monkeypatch):
    queued = Mock()
    monkeypatch.setattr(notices, "fanout", queued)

    notices.notify_settled.__wrapped__(SimpleNamespace(member_id=None), 40, "12.50", "inr")

    queued.assert_not_called()

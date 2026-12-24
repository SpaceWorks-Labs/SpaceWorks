"""B03 F3: order expiry calls the payment provider before the event lock, never under it."""
from types import SimpleNamespace

from apps.events import reminders_payments as sweep
from apps.payments import reconciliation_rail as rail_module


def _payment(**values):
    return SimpleNamespace(**{"pk": 5, "provider": "stripe", "online_rail": "hosted", "external_order_id": "",
                              "stripe_checkout_session_id": "cs_1", "stripe_payment_intent_id": "",
                              "stripe_checkout_session_expired_at": None, **values})


def test_a_failed_close_is_recorded_as_not_closed(monkeypatch):
    monkeypatch.setattr(rail_module, "_expire_checkout_best_effort", lambda payment, **_: False)
    rail = rail_module.close_rail_unlocked(_payment())
    assert rail.closed is False and rail.expired_at is None


def test_a_closed_rail_does_not_cover_a_newer_checkout(monkeypatch):
    monkeypatch.setattr(rail_module, "_expire_checkout_best_effort", lambda payment, **_: True)
    rail = rail_module.close_rail_unlocked(_payment())
    assert rail.covers(_payment())
    assert not rail.covers(_payment(stripe_checkout_session_id="cs_2"))
    assert not rail.covers(_payment(pk=6))


def test_the_provider_is_called_before_the_locked_command(monkeypatch):
    calls = []
    order = SimpleNamespace(series_id=None, event="event")
    rows = SimpleNamespace(select_related=lambda *a: rows, filter=lambda **k: rows, first=lambda: order)
    monkeypatch.setattr(sweep, "EventOrder", SimpleNamespace(objects=rows))
    monkeypatch.setattr(sweep, "_close_expired_rail", lambda row: calls.append("provider") or "closed-rail")
    monkeypatch.setattr(sweep, "_expire_event", lambda event, **values: calls.append(values["rail"]))
    sweep.expire(1)
    assert calls == ["provider", "closed-rail"]

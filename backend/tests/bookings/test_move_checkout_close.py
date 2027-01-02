"""B03 r2 F7: the move closes a linked checkout outside its locks. No database."""
from types import SimpleNamespace

from apps.bookings import booking_move_money as money
from apps.bookings import services_staff_edit
from apps.machines import quote_rail, service_workflow_review
from apps.payments import gateway_poll


def test_the_close_runs_strictly_and_the_rail_reaches_the_locked_step(monkeypatch):
    payment = SimpleNamespace(pk=7, makerspace_id=1)
    monkeypatch.setattr(money, "Payment", SimpleNamespace(objects=SimpleNamespace(get=lambda **_: payment)))
    monkeypatch.setattr(money, "assert_write_allowed", lambda _: None)
    monkeypatch.setattr(money, "close_rail_unlocked", lambda row, **kwargs: (row, kwargs))
    assert money.close_for_move(7) == (payment, {"require_remote_close": True})
    with money.with_closed_rail("rail"):
        assert money._closed_rail.get() == "rail"
    assert money._closed_rail.get() is None
    assert money.CheckoutMustClose(7).payment_id == 7
    assert all((services_staff_edit, quote_rail, service_workflow_review, gateway_poll))

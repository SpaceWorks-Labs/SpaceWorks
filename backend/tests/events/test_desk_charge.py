"""B03 r2 F4 (decision 2254): the desk reads seats and total before taking money. No database."""
from types import SimpleNamespace

from apps.events import event_authority, feature_gates, services_checkin


def test_an_order_charge_names_all_its_seats(monkeypatch):
    monkeypatch.setattr(event_authority, "require", lambda *a: None)
    monkeypatch.setattr(feature_gates, "require_feature", lambda *a: None)
    monkeypatch.setattr(services_checkin, "pending_ticket_charge",
                        lambda _: SimpleNamespace(pk=4, amount=30, currency="INR"))
    lines = [SimpleNamespace(kind="ticket", quantity=3, seats_per_unit=1),
             SimpleNamespace(kind="addon", quantity=2, seats_per_unit=0)]
    order = SimpleNamespace(lines=SimpleNamespace(all=lambda: lines))
    registration = SimpleNamespace(event=object(), order_seat=SimpleNamespace(order=order))
    assert services_checkin.desk_charge(registration, actor=None) == {
        "payment_id": 4, "amount": 30, "currency": "INR", "seats": 3}


def test_a_team_ticket_names_every_seat(monkeypatch):
    monkeypatch.setattr(event_authority, "require", lambda *a: None)
    monkeypatch.setattr(feature_gates, "require_feature", lambda *a: None)
    monkeypatch.setattr(services_checkin, "pending_ticket_charge",
                        lambda _: SimpleNamespace(pk=4, amount=30, currency="INR"))
    lines = [SimpleNamespace(kind="ticket", quantity=1, seats_per_unit=5)]
    order = SimpleNamespace(lines=SimpleNamespace(all=lambda: lines))
    registration = SimpleNamespace(event=object(), order_seat=SimpleNamespace(order=order))
    assert services_checkin.desk_charge(registration, actor=None)["seats"] == 5

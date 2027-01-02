"""A notice follows the switch of its own matter, not the module its family is filed under."""
import pytest

from apps.integrations import notification_resolution

from .test_d15_reach_default import _world

# (source_kind, event, feature, stream, own modules, own capabilities, audience)
OWN = [
    ("shop.order", "shop_order_ready", "payments", "payments", ("shop",), (), "requester"),
    ("shop.stock", "shop_low_stock", "payments", "payments", ("shop",), (), "staff"),
    ("payments.donations", "donation_received", "payments", "payments", (), ("finance.donations",), "requester"),
    ("payments.donations", "pledge_due", "payments", "payments", (),
     ("finance.donations", "finance.recurring_donations"), "requester"),
    ("payments.donations", "perk_due", "payments", "payments", (),
     ("finance.donations", "finance.sponsors"), "staff"),
    ("maintenance.subject_schedule", "maintenance_overdue", "hardware_requests", "hardware",
     ("inventory",), ("loans.enabled", "inventory.maintenance"), "staff"),
    ("maintenance.issue_report", "issue_reported", "maintenance", "maintenance",
     ("machines",), ("machines.issue_reporting",), "staff"),
    ("maintenance.incident", "incident_reported", "maintenance", "maintenance", (), ("safety.incidents",), "staff"),
    ("card_designs.card_notice", "event_card_issued", "members", "membership",
     ("events",), ("events.id_cards",), "requester"),
]


def _eligible(monkeypatch, row, *, drop=(), without=()):
    from apps.integrations import staff_notifications

    source_kind, event, feature, stream, modules, capabilities, audience = row
    matter = (source_kind, event, feature, stream, modules, capabilities)
    envelope = _world(monkeypatch, matter, "member", audience=audience, drop=drop)
    envelope.makerspace.enabled_features = [key for key in envelope.makerspace.enabled_features if key not in without]
    monkeypatch.setattr(staff_notifications, "staff_user_ids_for_feature", lambda *_, **_more: [8])
    return notification_resolution.eligible(envelope)


@pytest.mark.parametrize("row", OWN, ids=lambda row: row[1])
def test_it_is_told_with_lending_and_membership_off(monkeypatch, row):
    assert _eligible(monkeypatch, row, drop=("request_workflow", "membership")) is True


@pytest.mark.parametrize("row", OWN, ids=lambda row: row[1])
def test_it_is_not_told_with_its_own_switch_off(monkeypatch, row):
    own_capabilities = tuple(key for key in row[5] if key != "loans.enabled")
    drop, without = (row[4], ()) if not own_capabilities else ((), (own_capabilities[-1],))

    assert _eligible(monkeypatch, row, drop=drop, without=without) is False

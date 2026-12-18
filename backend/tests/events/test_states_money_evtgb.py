"""EVT-GAP-B states cells for the event money routes (decisions 1123, 1150, 1169): add-ons, tickets, promos,
refund policy, sales settings, series pass types and venue fees, driven on a LIVE (published) and a CLOSED
(completed, cancelled) event with a valid body and exact assertions.

Observed contract (EVT-GAP-B discovery evtgb-1): none of these routes gates on the event's own status, so a
terminal event still takes configuration. The one exception that is a money defect and is fixed here: a
CANCELLED event must never charge its venue fee (`venue_fee_event_cancelled`), because the retry job would
otherwise bill the host of an event that no longer happens.
"""
from datetime import time
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.events.models import (
    Event, EventAddon, EventPassType, EventPromoCode, EventSalesSettings, EventSeries, EventTicketType, EventVenueFee,
)
from apps.payments.models import Payment
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import l6_space, make_staff
from tests.events.ticketing_helpers import open_event

pytestmark = pytest.mark.django_db
CLOSED = ["completed", "cancelled"]
POLICY = {"enabled": True, "full_before_minutes": 1440, "partial_before_minutes": 60, "partial_percent": 50,
          "cancellation_fee": "0"}


def _world(status):
    space = l6_space("evtgb-" + status)
    staff = make_staff(space)
    event = open_event(space)
    Event.objects.filter(pk=event.pk).update(status=status)
    return space, client_for(staff), staff, event


def _series(space, status):
    return EventSeries.objects.create(
        makerspace=space, title="Season", recurrence_timezone="UTC", dtstart_local_date=timezone.now().date(),
        dtstart_local_time=time(10), recurrence_rule="FREQ=WEEKLY;COUNT=2", duration_minutes=60, status=status)


def _url(name, pk):
    return reverse(name, args=[pk])


@pytest.mark.parametrize("status", ["published", *CLOSED])
def test_addon_create_patch_delete_in_every_event_state(status):
    _space, c, _staff, event = _world(status)
    created = c.post(_url("admin-event-addons", event.pk), {"name": "Kit", "amount": "4.00", "kind": "kit", "stock": 3}, format="json")
    assert created.status_code == 201 and (created.data["name"], created.data["amount"], created.data["stock"]) == ("Kit", "4.00", 3)
    addon = EventAddon.objects.get(event=event)
    patched = c.patch(_url("admin-event-addon-detail", addon.pk), {"name": "Kit2"}, format="json")
    assert patched.status_code == 200 and patched.data["name"] == "Kit2"
    assert c.delete(_url("admin-event-addon-detail", addon.pk)).status_code == 204
    assert not EventAddon.objects.filter(event=event).exists()


@pytest.mark.parametrize("status", ["published", *CLOSED])
def test_ticket_create_in_every_event_state(status):
    _space, c, _staff, event = _world(status)
    response = c.post(_url("admin-event-tickets", event.pk), {"name": "T", "amount": "5.00", "audience": "public"}, format="json")
    assert response.status_code == 201 and response.data["amount"] == "5.00"
    assert EventTicketType.objects.get(event=event).name == "T"


@pytest.mark.parametrize("status", ["published", *CLOSED])
def test_promo_create_then_revoke_in_every_event_state(status):
    _space, c, _staff, event = _world(status)
    created = c.post(_url("admin-event-promos", event.pk), {"percent_off": 20}, format="json")
    assert created.status_code == 201 and created.data["percent_off"] == 20 and created.data["code"]
    promo = EventPromoCode.objects.get(event=event)
    assert promo.revoked_at is None
    revoked = c.post(_url("admin-event-promo-revoke", promo.pk), {}, format="json")
    assert revoked.status_code == 200 and revoked.data["revoked_at"] is not None
    promo.refresh_from_db()
    assert promo.revoked_at is not None


@pytest.mark.parametrize("status", ["published", *CLOSED])
def test_refund_policy_override_in_every_event_state(status):
    _space, c, _staff, event = _world(status)
    response = c.post(_url("admin-event-refund-policy", event.pk), POLICY, format="json")
    assert response.status_code == 200 and response.data["overridden"] is True and response.data["locked"] is False
    assert response.data["terms"]["partial_percent"] == "50"
    assert EventSalesSettings.objects.get(event=event).refund_override is True


@pytest.mark.parametrize("status", ["published", *CLOSED])
def test_sales_settings_put_in_every_event_state(status):
    _space, c, _staff, event = _world(status)
    response = c.put(_url("admin-event-sales-settings", event.pk), {"max_tickets_per_order": 4, "transfers_allowed": True}, format="json")
    assert response.status_code == 200 and response.data["max_tickets_per_order"] == 4
    row = EventSalesSettings.objects.get(event=event)
    assert (row.max_tickets_per_order, row.transfers_allowed) == (4, True)


@pytest.mark.parametrize("status", ["published", *CLOSED])
def test_series_pass_type_create_and_patch_in_every_series_state(status):
    space, c, _staff, _event = _world("published")
    series = _series(space, status)
    created = c.post(_url("admin-event-series-pass-types", series.pk), {"name": "Season", "amount": "30.00"}, format="json")
    assert created.status_code == 201 and created.data["amount"] == "30.00"
    row = EventPassType.objects.get(series=series)
    patched = c.patch(_url("admin-event-pass-type-detail", row.pk), {"name": "Season2"}, format="json")
    assert patched.status_code == 200 and patched.data["name"] == "Season2" and patched.data["amount"] == "30.00"


def _configure(c, event, staff):
    put = c.put(_url("admin-event-venue-fee", event.pk), {"payer_id": staff.pk, "mode": "custom", "basis": "flat", "amount": "10.00"}, format="json")
    assert put.status_code == 200 and (put.data["mode"], put.data["amount"]) == ("custom", "10.00")
    return put


@pytest.mark.parametrize("status", ["published", "completed"])
def test_venue_fee_configure_then_charge_bills_the_payer_once(status):
    _space, c, staff, event = _world(status)
    _configure(c, event, staff)
    assert EventVenueFee.objects.get(event=event).status == "configured"
    charged = c.post(_url("admin-event-venue-fee-charge", event.pk), {}, format="json")
    assert charged.status_code == 200 and charged.data["status"] == "charged"
    assert Payment.objects.filter(subject_type="event_venue_fee", subject_id=EventVenueFee.objects.get(event=event).pk).count() == 1
    again = c.post(_url("admin-event-venue-fee-charge", event.pk), {}, format="json")
    assert again.status_code == 409 and again.data["code"] == "venue_fee_charged"


def _cancelled_charge(c, event):
    return c.post(_url("admin-event-venue-fee-charge", event.pk), {}, format="json")


def test_a_cancelled_event_never_charges_its_venue_fee():
    _space, c, staff, event = _world("published")
    _configure(c, event, staff)
    Event.objects.filter(pk=event.pk).update(status="cancelled")
    response = _cancelled_charge(c, event)
    assert response.status_code == 409 and response.data["code"] == "venue_fee_event_cancelled"
    assert EventVenueFee.objects.get(event=event).status == "configured"
    assert not Payment.objects.filter(subject_type="event_venue_fee").exists()


def test_stub_cancelled_guard_lets_the_bad_charge_through(monkeypatch):
    """Twin (decision 1135): the cancelled event reads as published inside the charge, as before the fix."""
    from apps.events import services
    real = services._locked_event

    def spoof(event_id, **kw):
        locked = real(event_id, **kw)
        locked.status = "published"
        return locked

    _space, c, staff, event = _world("published")
    _configure(c, event, staff)
    Event.objects.filter(pk=event.pk).update(status="cancelled")
    monkeypatch.setattr(services, "_locked_event", spoof)
    response = _cancelled_charge(c, event)
    assert response.status_code == 200 and response.data["status"] == "charged"
    assert Payment.objects.filter(subject_type="event_venue_fee").count() == 1


@pytest.mark.parametrize("status", CLOSED)
def test_a_closed_event_still_configures_but_cannot_be_republished(status):
    """Venue fee configuration is allowed on a closed event; the lifecycle routes refuse it with typed 409s."""
    _space, c, staff, event = _world(status)
    _configure(c, event, staff)
    expect = {"publish": "Only draft events can be published.",
              "complete": f"Cannot transition event from {status} to completed.",
              "cancel": f"Cannot transition event from {status} to cancelled."}
    for action, detail in expect.items():
        response = c.post(_url(f"admin-event-{action}", event.pk), {}, format="json")
        assert (response.status_code, response.data) == (409, {"detail": detail, "code": "invalid_transition"}), action
    assert Decimal(EventVenueFee.objects.get(event=event).amount) == Decimal("10.00")


def test_pass_type_detail_refuses_anonymous_wrong_role_and_foreign_exactly_like_a_missing_id():
    """Roles and tenancy for the sub-object route the sweep cannot reach (its <pk> is a pass type id)."""
    from rest_framework.test import APIClient
    from tests.account_split.sweep_g2_helpers import staff_user
    space, c, staff, _event = _world("published")
    series = _series(space, "published")
    row = EventPassType.objects.create(makerspace=space, series=series, name="Season", amount=Decimal("30"))
    url = _url("admin-event-pass-type-detail", row.pk)
    body = {"name": "Hijack"}
    anon = APIClient().patch(url, body, format="json")
    assert (anon.status_code, anon.data["code"]) == (401, "not_authenticated")
    foreign_space = l6_space("evtgb-pt-foreign")
    foreign = client_for(make_staff(foreign_space))
    real = foreign.patch(url, body, format="json")
    missing = foreign.patch(_url("admin-event-pass-type-detail", 999999991), body, format="json")
    assert (real.status_code, real.data["code"]) == (missing.status_code, missing.data["code"]) == (404, "not_found")
    for username, role in (("evtgb-pt-member", "custom"), ("evtgb-pt-machine", "machine_manager")):
        other = client_for(staff_user(space, username, staff_role=role)).patch(url, body, format="json")
        # Decision 1204 (event_authority.refuse): staff standing in the space is 403, a plain member is the missing-id 404.
        expected = (403, "permission_denied") if role == "machine_manager" else (404, "not_found")
        assert (other.status_code, other.data["code"]) == expected, role
    row.refresh_from_db()
    assert row.name == "Season"


# EVT-GAP-B2: the strict xfail that held this defect was removed with the fix (bare NotFound in EventPassTypeDetailView.patch).
def test_pass_type_detail_foreign_and_missing_have_the_same_message():
    space, _c, _staff, _event = _world("published")
    row = EventPassType.objects.create(makerspace=space, series=_series(space, "published"), name="Season", amount=Decimal("30"))
    foreign = client_for(make_staff(l6_space("evtgb-pt-oracle")))
    real = foreign.patch(_url("admin-event-pass-type-detail", row.pk), {"name": "x"}, format="json")
    missing = foreign.patch(_url("admin-event-pass-type-detail", 999999991), {"name": "x"}, format="json")
    assert (real.status_code, real.data) == (missing.status_code, missing.data) == (404, {"detail": "Not found.", "code": "not_found"})

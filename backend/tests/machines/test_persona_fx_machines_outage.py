"""persona-fx-machines F1, F2, F3: a machine going out of service, whatever the screen.

F1: taking it down tells each booker and booking staff once, and lists the bookings; bringing it
back tells the same bookers; the Issue service-state path after the drawer sends nothing more.
F2: an offline machine refuses bookings like one under repair. F3: a live session ends at that
moment and is flagged for "To check".
"""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.bookings.busy_overlay import busy_blocks
from apps.bookings.exceptions import MachineUnderRepair
from apps.bookings.models import BookableSpace, Booking
from apps.machines import booking_gate, services
from apps.machines.models import Machine, MachineSession
from apps.maintenance.repairs import machine_outage_notices, notify, service_state
from tests.machines.session_helpers import open_session, session_world
from tests.maintenance.l16_helpers import switch

pytestmark = pytest.mark.django_db


def outage_world(slug, *, billing=False):
    w = session_world(slug, billing=billing)
    w.space.enabled_modules = sorted(set(w.space.enabled_modules or []) | {"bookings", "machines"})
    w.space.save(update_fields=["enabled_modules"])
    switch(w.space, on=("machines.maintenance", "machines.time_booking", "machines.repairs"))
    machine = w.machines[0]
    room = BookableSpace.objects.create(makerspace=w.space, name="Laser time", approval_mode="instant", machine=machine)
    soon = timezone.now() + timedelta(days=1)
    bookings = [Booking.objects.create(space=room, member=w.member, name=f"Booker {i}", email=f"booker{i}@example.test",
                                       starts_at=soon + timedelta(hours=2 * i), ends_at=soon + timedelta(hours=2 * i + 1),
                                       status="confirmed") for i in range(2)]
    return w, machine, room, bookings


@pytest.fixture
def sent(monkeypatch):
    calls = {"email": [], "staff": []}
    monkeypatch.setattr(notify, "_email", lambda space, to, subject, body, **kw: calls["email"].append((to, kw["event"])) or 1)
    monkeypatch.setattr(machine_outage_notices, "fanout", lambda **kw: calls["staff"].append(kw) or True)
    return calls


def test_drawer_down_tells_each_booker_and_staff_once_lists_bookings_and_back_tells_them_again(sent):
    w, machine, _room, bookings = outage_world("fx-outage")
    client = APIClient()
    client.force_authenticate(w.staff)
    url = reverse("admin-machine-set-status", args=[machine.pk])
    down = client.post(url, {"status": "maintenance", "reason": "Belt"}, format="json")
    assert down.status_code == 200, down.content
    assert [row["id"] for row in down.json()["affected_bookings"]] == [b.pk for b in bookings]
    assert sent["email"] == [(b.email, "machine_repair") for b in bookings]
    assert len(sent["staff"]) == 1 and sent["staff"][0]["event"] == "room_outage"
    # The Issue service-state page on a machine already down sends nothing more.
    service_state.set_state(w.staff, w.space, subject_type="machine", subject=Machine.objects.get(pk=machine.pk),
                            in_service=False)
    assert len(sent["email"]) == 2 and len(sent["staff"]) == 1
    back = client.post(url, {"status": "idle"}, format="json")
    assert back.status_code == 200 and back.json()["affected_bookings"] == []
    assert sent["email"][2:] == [(b.email, "machine_back_in_service") for b in bookings]


def test_offline_to_maintenance_is_not_a_second_outage(sent):
    w, machine, _room, bookings = outage_world("fx-outage-swap")
    services.set_status(machine, w.staff, "offline")
    swapped = services.set_status(Machine.objects.get(pk=machine.pk), w.staff, "maintenance")
    # r2 F3: still one outage (nobody told twice), but staff keep seeing the bookings inside it.
    assert [row.pk for row in swapped.affected_bookings] == [b.pk for b in bookings]
    assert len(sent["email"]) == 2 and len(sent["staff"]) == 1


def test_issue_page_putting_an_offline_machine_under_repair_still_lists_its_bookings(sent):
    w, machine, _room, bookings = outage_world("fx-outage-swap-issue")
    services.set_status(machine, w.staff, "offline")
    result = service_state.set_state(w.staff, w.space, subject_type="machine", subject=Machine.objects.get(pk=machine.pk),
                                     in_service=False, reason="Belt")
    assert [row.pk for row in result["bookings"]] == [b.pk for b in bookings]
    assert len(sent["email"]) == 2 and len(sent["staff"]) == 1


def test_affected_bookings_are_hidden_from_staff_without_booking_authority(sent, monkeypatch):
    from apps.accounts import rbac
    w, machine, _room, _bookings = outage_world("fx-outage-hidden")
    real = rbac.can
    monkeypatch.setattr(rbac, "can", lambda user, action, *a, **k: False if action == rbac.Action.MANAGE_BOOKINGS
                        else real(user, action, *a, **k))
    client = APIClient()
    client.force_authenticate(w.staff)
    response = client.post(reverse("admin-machine-set-status", args=[machine.pk]), {"status": "offline"}, format="json")
    assert response.status_code == 200 and response.json()["affected_bookings"] == []


def test_offline_machine_refuses_an_overlapping_booking_and_the_overlay_shows_it():
    w, machine, room, _bookings = outage_world("fx-offline-gate")
    Machine.objects.filter(pk=machine.pk).update(status="offline")
    machine.refresh_from_db()
    start = timezone.now() + timedelta(hours=1)
    with pytest.raises(MachineUnderRepair):
        booking_gate.refuse_if_under_repair(machine, start, start + timedelta(hours=1))
    room.refresh_from_db()
    kinds = [row["kind"] for row in busy_blocks(room, timezone.now(), timezone.now() + timedelta(days=1), staff=True)]
    assert "machine_repair" in kinds


def test_live_session_ends_when_the_machine_goes_down_and_is_flagged(sent):
    w, machine, _room, _bookings = outage_world("fx-outage-session")
    session = open_session(w, machine=machine, minutes_ago=30)
    services.set_status(machine, w.staff, "maintenance")
    session.refresh_from_db()
    assert session.ended_at is not None and session.flagged
    assert session.stop_reason == MachineSession.StopReason.STAFF
    assert 29 <= session.duration_minutes <= 31  # charged only up to the stop
    logs = [row.meta for row in AuditLog.objects.filter(action="machine_session.auto_stopped")
            if row.meta.get("session_id") == session.pk]
    assert [meta["cause"] for meta in logs] == ["machine_out_of_service"]


def test_a_billable_session_stopped_by_an_outage_is_charged_once_on_confirmation_r2_f4(sent):
    """r2 F4: the outage stop on a billable session goes through the charge seams. No charge before
    staff confirm (it is flagged), the confirmed charge covers only the minutes up to the stop, and
    coming back into service opens or charges nothing."""
    from apps.machines import sessions_billing, sessions_service
    from apps.payments.models import Payment
    w, machine, _room, _bookings = outage_world("fx-outage-billed", billing=True)
    rate = sessions_billing.start_quote(machine, w.member)
    assert rate.total > 0
    session = open_session(w, machine=machine, minutes_ago=30, billable=True, quote_snapshot=rate.to_snapshot(),
                           quote_digest=rate.digest)
    services.set_status(Machine.objects.get(pk=machine.pk), w.staff, "maintenance")
    session.refresh_from_db()
    ended = session.ended_at
    assert ended is not None and session.flagged and 29 <= session.duration_minutes <= 31
    assert sessions_billing.payment_for(session) is None  # held for "To check"

    sessions_service.confirm(session, w.staff)
    charges = Payment.objects.filter(makerspace=w.space, subject_type=Payment.SubjectType.MACHINE_SESSION,
                                     subject_id=session.pk)
    assert charges.count() == 1
    assert 29 <= charges.get().pricing_snapshot["session"]["minutes"] <= 31

    services.set_status(Machine.objects.get(pk=machine.pk), w.staff, "idle")
    assert MachineSession.objects.filter(member=w.member).count() == 1
    session.refresh_from_db()
    assert session.ended_at == ended and charges.count() == 1

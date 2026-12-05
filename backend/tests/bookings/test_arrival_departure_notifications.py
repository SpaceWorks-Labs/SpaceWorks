"""605(c): normal scans are audit-only; reversal and resolution are private facts."""
import pytest
from apps.bookings.services_arrival import confirm_arrival, reverse_arrival
from apps.bookings.services_departure import record_departure, resolve_issue
from apps.bookings.models_departure import BookingIssue
from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.notification_sources import source_eligible
from tests.bookings.arrival_helpers import world, clock

pytestmark = [pytest.mark.django_db, pytest.mark.area_bookings]


def test_reversal_and_resolution_emit_once_but_scans_are_audit_only(monkeypatch, settings):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    w = world("booking-outcome-notice")
    clock(monkeypatch, w.booking.starts_at)
    arrived = confirm_arrival(w.resource, w.credential, actor=w.scanner)
    confirm_arrival(w.resource, w.credential, actor=w.scanner)
    assert NotificationEnvelope.objects.filter(source_kind="bookings.outcome").count() == 0
    reversed_row = reverse_arrival(arrived, actor=w.scanner)
    assert reversed_row.arrived_at is None
    assert reversed_row.status == "confirmed"
    notices = NotificationEnvelope.objects.filter(source_kind="bookings.outcome", event="arrival_reversed")
    assert set(notices.values_list("recipient_id", "audience")) == {(w.owner.pk, "requester"), (w.manager.pk, "staff")}
    assert all(source_eligible(row) for row in notices)
    record_departure(reversed_row, actor=w.owner, outcome="issue", remark="A problem", source="member")
    assert NotificationEnvelope.objects.filter(event__in=["arrival_confirmed", "departure_recorded"]).count() == 0
    issue = BookingIssue.objects.get(booking=w.booking)
    resolve_issue(issue, actor=w.manager, note="Private resolution note")
    resolve_issue(issue, actor=w.manager, note="Ignored duplicate")
    resolved = NotificationEnvelope.objects.filter(source_kind="bookings.outcome", event="issue_resolved")
    assert set(resolved.values_list("recipient_id", "audience")) == {(w.owner.pk, "requester"), (w.manager.pk, "staff")}
    assert all("Private resolution note" not in row.message_body for row in resolved)
    assert all(source_eligible(row) for row in resolved)
    w.tenant.enabled_modules = [key for key in w.tenant.enabled_modules if key != "bookings"]
    w.tenant.save(update_fields=["enabled_modules"])
    assert all(source_eligible(row) is False for row in resolved)
    w.tenant.enabled_modules.append("bookings")
    w.tenant.save(update_fields=["enabled_modules"])
    assert all(source_eligible(row) is True for row in resolved)
    assert resolved.count() == 2

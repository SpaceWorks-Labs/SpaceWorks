"""G08: effective deadline, linked loan and one optional owner intent move together."""
from datetime import timedelta
import pytest
from django.db import transaction
from apps.audit.models import AuditLog
from apps.hardware_requests import workflow
from apps.hardware_requests.models import PublicToolLoan
from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.notification_sources import source_eligible, render
from tests.hardware_requests.loan_policy_helpers import setup_loan
from tests.return_helpers import make_member

pytestmark = [pytest.mark.django_db, pytest.mark.area_lending]


@pytest.mark.parametrize("days", [-1, 2, None])
def test_effective_extension_shortening_and_clear_notify_once(days, settings):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    space, owner, _, _, row, _, _ = setup_loan("notice-due")
    space.timezone = "Asia/Kolkata"
    space.save(update_fields=["timezone"])
    staff = make_member("notice-due-staff", space)
    before = row.return_due_at
    due = before + timedelta(days=days) if days is not None else None
    changed = workflow.set_return_due(staff, row, due)
    assert changed.return_due_at == due
    assert changed.return_reminder_sent_at is None
    assert PublicToolLoan.objects.get(request=row).due_at == due
    envelopes = NotificationEnvelope.objects.filter(source_kind="hardware.outcome", event="return_due_changed")
    assert list(envelopes.values_list("recipient_id", "audience")) == [(owner.pk, "requester")]
    notice = envelopes.get()
    assert source_eligible(notice) is True
    message = render(notice)
    assert notice.context["old_due"] in message["text"]
    assert notice.context["new_due"] in message["text"]
    assert "IST" in notice.context["old_due"]
    assert AuditLog.objects.get(action="request.return_due_updated").meta == {
        "old_due_at": before.isoformat(), "return_due_at": due.isoformat() if due else None}
    workflow.set_return_due(staff, changed, due)
    assert envelopes.count() == 1
    assert AuditLog.objects.filter(action="request.return_due_updated").count() == 1
    assert NotificationEnvelope.objects.filter(event="renewed").count() == 0


def test_guest_cap_is_aligned_before_noop_detection_and_rollback_is_silent(monkeypatch, settings):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    space, _, _, _, row, _, _ = setup_loan("notice-due-cap")
    staff = make_member("notice-due-cap-staff", space)
    capped = row.return_due_at - timedelta(hours=2)
    monkeypatch.setattr("apps.hardware_requests.handover_workflow.guest_lending.cap_due", lambda *a, **kw: capped)
    changed = workflow.set_return_due(staff, row, row.return_due_at + timedelta(days=2))
    assert changed.return_due_at == capped
    assert PublicToolLoan.objects.get(request=row).due_at == capped
    workflow.set_return_due(staff, changed, capped + timedelta(days=5))
    assert NotificationEnvelope.objects.filter(event="return_due_changed").count() == 1
    monkeypatch.setattr("apps.hardware_requests.handover_workflow.guest_lending.cap_due", lambda *a, **kw: capped + timedelta(days=1))
    with pytest.raises(RuntimeError, match="rollback"):
        with transaction.atomic():
            workflow.set_return_due(staff, changed, capped + timedelta(days=1))
            raise RuntimeError("rollback")
    row.refresh_from_db()
    assert row.return_due_at == capped
    assert NotificationEnvelope.objects.filter(event="return_due_changed").count() == 1


def test_terminal_deadline_change_is_exact_conflict_and_silent(settings):
    from rest_framework.test import APIClient
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    space, _, _, _, row, _, _ = setup_loan("notice-due-terminal")
    staff = make_member("notice-due-terminal-staff", space)
    row.status = "returned"
    row.save(update_fields=["status"])
    client = APIClient()
    client.force_authenticate(staff)
    response = client.post(f"/api/v1/admin/requests/{row.pk}/return-due", {"return_due_at": None}, format="json")
    assert response.status_code == 409, response.data
    assert response.data["code"] == "invalid_transition"
    assert NotificationEnvelope.objects.filter(event="return_due_changed").count() == 0

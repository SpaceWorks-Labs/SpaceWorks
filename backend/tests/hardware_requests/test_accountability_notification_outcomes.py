"""Liability triage stays optional; account access confirmations have security receipt authority."""
import pytest
from django.utils import timezone
from apps.audit.models import AuditLog
from apps.hardware_requests.models import PublicProblemReport, RequesterAccountability
from apps.hardware_requests.problem_report_workflow import triage_problem_report
from apps.hardware_requests.self_checkout_issue import checkout_tool
from apps.hardware_requests.self_checkout_returns import return_tool
from apps.boxes.models import QrCode
from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.models_email import EmailLog
from apps.integrations.notification_resolution import eligible
from apps.integrations.notification_sources import render
from tests.hardware_requests.handout_support_cx11b_g4 import handout_world

pytestmark = [pytest.mark.django_db, pytest.mark.area_lending]


@pytest.mark.parametrize("outcome", ["no_issue", "damaged", "missing", "needs_fix"])
def test_each_triage_outcome_keeps_evidence_and_exact_private_audiences(outcome, monkeypatch, settings):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    space, client, actor, product, issue, returned = handout_world(False, monkeypatch)
    space.enabled_modules = sorted(set(space.enabled_modules) | {"reports"})
    space.save(update_fields=["enabled_modules"])
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    checkout_tool(space, actor, qr.payload, evidence_id=issue.pk)
    loan = return_tool(space, actor, qr.payload, evidence_id=returned.pk, remark="Returned")
    report = PublicProblemReport.objects.create(makerspace=space, loan=loan, request=loan.request,
        requester=actor, note="Private original note")
    row = triage_problem_report(report, actor, outcome=outcome,
        resolutions=[] if outcome == "no_issue" else [{"item_id": loan.request.items.get().pk, "quantity": 1}],
        note="Private liability note", evidence_id=returned.pk)
    assert row.outcome == outcome
    assert row.resolved_at is not None
    assert loan.request.issue_evidence_id == issue.pk
    notices = NotificationEnvelope.objects.filter(source_kind="hardware.outcome", event="problem_report_triaged")
    if outcome == "no_issue":
        assert notices.count() == 0
        assert RequesterAccountability.objects.filter(request=loan.request).count() == 0
    else:
        assert set(notices.values_list("recipient_id", "audience")) == {(actor.pk, "requester"), (actor.pk, "staff")}
        liability = RequesterAccountability.objects.get(request=loan.request)
        assert (liability.evidence_photo_id, liability.quantity) == (returned.pk, 1)
        assert all("Private" not in render(notice)["text"] for notice in notices)
    assert AuditLog.objects.filter(action="problem_report.triaged", target_id=str(report.pk)).count() == 1
    count = notices.count()
    response = client.post(f"/api/v1/admin/makerspace/{space.pk}/problem-reports/{report.pk}/triage",
        {"outcome": "no_issue"}, format="json")
    assert response.status_code == 409, response.data
    assert response.data["code"] == "invalid_transition"
    from tests.return_helpers import make_space
    foreign = make_space("triage-notice-foreign")
    response = client.post(f"/api/v1/admin/makerspace/{foreign.pk}/problem-reports/{report.pk}/triage",
        {"outcome": "no_issue"}, format="json")
    assert response.status_code == 404, response.data
    assert response.data["code"] == "not_found"
    assert notices.count() == count


def test_restriction_and_restoration_use_mandatory_receipts_not_general_standing(monkeypatch, settings):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    space, _, actor, product, issue, _ = handout_world(False, monkeypatch)
    actor.email = "accountability-owner@example.test"
    actor.save(update_fields=["email"])
    # An address edit deliberately clears verification; prove the current mailbox.
    actor.email_verified_at = timezone.now()
    actor.save(update_fields=["email_verified_at"])
    actor.refresh_from_db()
    assert (actor.email, actor.email_verified_at is not None) == ("accountability-owner@example.test", True)
    from apps.notifications.models_preferences import NotificationPreference
    NotificationPreference.objects.create(makerspace=space, user=actor, category="api_access", channels=[],
        event_overrides={"access_restricted": False, "access_restored": False},
        quiet_hours={"start": "00:00", "end": "23:59", "timezone": "UTC"})
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    loan = checkout_tool(space, actor, qr.payload, evidence_id=issue.pk)
    notice = NotificationEnvelope.objects.get(source_kind="hardware.request", source_id=str(loan.request_id), audience="requester")
    actor.access_status = "restricted"
    actor.save(update_fields=["access_status"])
    assert eligible(notice) is False
    logs = EmailLog.objects.filter(source_kind="accounts.authority_change", recipient_id=actor.pk)
    assert list(logs.values_list("event", flat=True)) == ["access_restricted"]
    from apps.accounts.authority_notices import prepare
    assert prepare(logs.get()) is True
    actor.access_status = "active"
    actor.save(update_fields=["access_status"])
    assert set(logs.values_list("event", flat=True)) == {"access_restricted", "access_restored"}
    receipts = AuditLog.objects.filter(action="account.authority_notice_queued", target_id=str(actor.pk))
    assert receipts.count() == 2
    from apps.accounts.platform_notice_preferences import validate
    from rest_framework.exceptions import ValidationError
    with pytest.raises(ValidationError) as refused:
        validate({"account.access_restored": False})
    assert (refused.value.status_code, refused.value.get_codes()) == (400, ["invalid"])

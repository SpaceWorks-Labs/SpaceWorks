"""Real certificate ownership and tenant admission precede failed private reads."""
import pytest

from apps.audit.models import AuditLog
from apps.events.models_certificates import EventAttendanceCertificate
from apps.integrations.notification_attachment_sources import AttachmentReference, DocumentDeliveryError
from apps.integrations import notification_certificate_media as media
from tests.census.cases_census_D06 import sites_for
from tests.census.completion_faults_D06 import StorageFault, exact_error, invoke_failure
from tests.census.faults_census_D06 import FAULTS
from tests.events.checkin_helpers import make_event, make_member, make_space, register

pytestmark = [pytest.mark.django_db, pytest.mark.area_events, pytest.mark.area_notifications]
OWNERS = {"apps/integrations/notification_certificate_media.py": ("render",)}


class CertificateDiagnosticFailure(AssertionError):
    pass


@pytest.mark.parametrize("site,fault", [(s, f) for s in sites_for("certificate_storage_completion") for f in FAULTS],
                         ids=lambda value: getattr(value, "key", value))
def test_certificate_render_failure_keeps_owner_and_immutable_pdf(site, fault, monkeypatch, caplog):
    import boto3
    space = make_space("census-certificate")
    member = make_member(space)
    event = make_event(space)
    registration = register(event, member, status="attended")
    row = EventAttendanceCertificate.objects.create(registration=registration, event=event,
        recipient_member=member, revision=1, recipient_name=member.display_name,
        event_title=event.title, event_starts_at=event.starts_at, event_ends_at=event.ends_at,
        issuer_name=space.name, object_key=f"events/{space.pk}/certificate.pdf",
        status="active", size_bytes=5, sha256="a" * 64)
    reference = AttachmentReference("events.certificate", row.pk, "certificate", "1")
    # Keep the installed programme resolver and every participant/standing check.
    assert media.authorize(reference, makerspace_id=space.pk, recipient_id=member.pk).certificate_id == row.pk
    before = EventAttendanceCertificate.objects.filter(pk=row.pk).values().get()
    audits = list(AuditLog.objects.order_by("pk").values())
    injected = StorageFault(site, fault)
    monkeypatch.setattr(boto3, "client", lambda *a, **kw: injected.sdk)
    result, error = invoke_failure(lambda: media.render(reference,
        makerspace_id=space.pk, recipient_id=member.pk), injected)
    exact_error(error, DocumentDeliveryError)
    assert str(error) == "document_render_failed"
    assert result is None
    assert EventAttendanceCertificate.objects.filter(pk=row.pk).values().get() == before
    assert list(AuditLog.objects.order_by("pk").values()) == audits
    assert injected.sdk.put_object.call_count == 0
    logs = [r for r in caplog.records if r.name == media.__name__
            and r.__dict__.get("error_code") == "document_render_failed"]
    if len(logs) != 1:
        raise CertificateDiagnosticFailure("Expected one sanitized certificate delivery diagnostic")

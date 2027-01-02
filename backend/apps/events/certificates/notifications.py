"""Subject-neutral personal envelopes and F's certificate document source adapter."""

from django.http import Http404
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.events.contributions.errors import SubjectRefused
from apps.events.credentials.errors import ProgrammeConflict
from apps.events.exceptions import EventInvalidTransition
from apps.events.models_certificates import EventAttendanceCertificate
from apps.integrations.notification_links import local_link
from apps.integrations.notification_outbox import emit
from apps.makerspaces.platform import module_enabled
from apps.makerspaces.servability import is_servable
from apps.integrations.fanout_jobs import deferred_fanout


@deferred_fanout()
def certificate_envelope(certificate, event_name):
    from apps.events.notice_admission import home_space_binding
    from apps.events.notification_envelopes import certificate_copy
    from apps.notifications.inbox import eligible_owner
    event = certificate.event
    space = event.makerspace
    if certificate.registration_id:
        space = certificate.registration.registered_via_makerspace or space
    with home_space_binding(event, space):
        if not certificate.recipient_member_id or not eligible_owner(space, certificate.recipient_member_id):
            return None
        subject, text = certificate_copy(certificate, event_name, event.title)
        return emit(makerspace=space, recipient=certificate.recipient_member, feature="events", stream="events",
                    event=event_name, audience="requester", source_kind="events.certificate",
                    source_id=str(certificate.pk), revision=str(certificate.revision), subject=certificate,
                    dedup_key=f"ev:certificate:{certificate.pk}:{certificate.revision}:{event_name}",
                    context={"event_id": event.pk, "certificate_id": certificate.pk},
                    rendered={"subject": subject, "text": text, "html": "",
                              "link": local_link(space, "member")})


def eligible(envelope):
    expected = {"certificate_ready": "active", "certificate_revoked": "revoked"}.get(envelope.event)
    row = EventAttendanceCertificate.objects.filter(pk=envelope.context.get("certificate_id"),
            event_id=envelope.context.get("event_id"), recipient_member_id=envelope.recipient_id,
            status=expected, revision=envelope.revision).select_related(
                "event__makerspace", "recipient_member",
            ).first() if expected else None
    if not row or not is_servable(row.event.makerspace) or not module_enabled(row.event.makerspace, "events"):
        return False
    if expected == "active":
        from .subjects import require_read
        try:
            require_read(row, row.recipient_member)
        except (EventInvalidTransition, Http404, NotFound, PermissionDenied, ProgrammeConflict, SubjectRefused):
            return False
    return True


def document_for_recipient(*, certificate_id, recipient_id, revision):
    """F calls this from private provider-media authorization; no badge source exists."""
    from .subjects import require_read
    row = EventAttendanceCertificate.objects.filter(pk=certificate_id, recipient_member_id=recipient_id,
                                                     revision=revision, status="active").first()
    if not row:
        return None
    require_read(row, row.recipient_member)
    return {"object_key": row.object_key, "sha256": row.sha256, "size_bytes": row.size_bytes,
            "content_type": "application/pdf", "filename": f"certificate-{row.serial}.pdf",
            "event_id": row.event_id, "recipient_id": recipient_id, "revision": row.revision}

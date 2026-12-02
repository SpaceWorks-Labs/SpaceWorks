"""A live owner-read admission around the PDF render, which decrypts the holder's private snapshot.

The render runs after the claim transaction closed, so under a strict HTTP request scope it holds no grant and the
decrypt raised `events_admission_required`. This admits exactly the certificate holder's own rows for the render
and nothing else; outside a strict scope (a worker) it yields unchanged.
"""
from contextlib import contextmanager

from django.shortcuts import get_object_or_404


@contextmanager
def render_read(certificate):
    from apps.encryption.events_admission import effective_grant, strict_active
    from apps.events.models_certificates import EventAttendanceCertificate
    from apps.events.runtime_admission import _admitting
    from apps.events.services_write_boundary import read_boundary

    event = certificate.event
    grant = effective_grant() if strict_active() else None
    covered = grant is not None and grant.scope.active and grant.lease.active and event.pk in grant.events
    if not strict_active() or covered or _admitting.get():
        yield
        return
    holder = certificate.recipient_member

    def standing(fresh):
        get_object_or_404(EventAttendanceCertificate.objects.only("pk"), pk=certificate.pk, event=fresh,
                          recipient_member_id=certificate.recipient_member_id)

    with read_boundary(event, actor=holder, command="certificates.render_admission.render_read", revalidate=standing,
                       context={"owner_member_id": certificate.recipient_member_id,
                                "read_subject": ("certificate_render", certificate.pk, certificate.recipient_member_id)}):
        yield

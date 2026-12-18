"""Decision 591(g): the member's own ticket/QR reads private data inside its own admission.

The credential payload (owner_payload -> unwrap) and the registration's private name are
read inside one fresh, owner-bound read admission: the owner still holds this
registration, the account is live and the events module is on. The grant is bound to the
owner as its subject (R26-2), so it opens only the owner's own rows.
"""
from django.shortcuts import get_object_or_404


def owner_ticket_read(registration, *, actor, project):
    from .answer_derivations.subjects import binding_for
    from .contracts.subjects import SubjectKind
    from .models import EventRegistration
    from .services_preflight import fresh_actor
    from .services_write_boundary import read_boundary
    from . import event_authority

    live_registration = None

    def standing(fresh):
        nonlocal live_registration
        from rest_framework.exceptions import NotFound
        if not event_authority._active(fresh_actor(actor)):
            raise NotFound()
        live_registration = get_object_or_404(
            EventRegistration, pk=registration.pk, event=fresh, member_id=actor.pk,
            status__in=(EventRegistration.Status.REGISTERED, EventRegistration.Status.ATTENDED),
        )
        live_registration.event = fresh
    with read_boundary(registration.event, actor=actor, command="member_ticket_read.owner_ticket_read",
                       revalidate=standing, context={"subject": binding_for(registration, SubjectKind.REGISTRATION)}):
        return project(live_registration)

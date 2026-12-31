"""Member certificate admission and holder lookup for registration and role subjects."""
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotFound

from apps.events.models_certificates import EventAttendanceCertificate
from apps.events.participant_access import participant_space
from apps.makerspaces.models import MakerspaceMembership
from apps.presence.guard import MemberPresenceRequired, require_active_account

from .subjects import require_read


def require_member_space(actor, makerspace_id):
    from apps.events.judging.boundary import active_member
    from apps.makerspaces.models import Makerspace
    from apps.makerspaces.platform import module_enabled
    from apps.makerspaces.servability import servable_queryset
    from apps.makerspaces.space_relation_rows import hide_unless_own
    from apps.events.contributions.models_roles import EventRoleAssignment
    from .signatory_models import EventCertificateSignatory
    active_member(actor)
    hide_unless_own(
        actor, makerspace_id,
        EventAttendanceCertificate.objects.filter(certificate_origin(makerspace_id), recipient_member=actor),
        EventCertificateSignatory.objects.filter(member=actor, event__makerspace_id=makerspace_id),
        # A helper at an event looks here for the thank-you before it is issued.
        EventRoleAssignment.objects.filter(member=actor, event__makerspace_id=makerspace_id))
    # An archived or hidden space answers exactly like a missing id (the bare NotFound below).
    space = servable_queryset(Makerspace.objects.filter(pk=makerspace_id)).first()
    if space is None or not module_enabled(space, "events"):
        raise NotFound()
    return space


def certificate_origin(makerspace_id):
    return Q(event__makerspace_id=makerspace_id) | Q(registration__registered_via_makerspace_id=makerspace_id)


def owner_certificate(actor, makerspace_id, certificate_id):
    from apps.events.member_history import reach_hosts
    reach_hosts(makerspace_id, member_id=actor.pk)
    row = get_object_or_404(EventAttendanceCertificate.objects.select_related(
        "event__makerspace", "registration",
    ), certificate_origin(makerspace_id), pk=certificate_id, recipient_member_id=actor.pk)
    from apps.makerspaces.servability import is_servable
    if not is_servable(row.event.makerspace):
        raise NotFound()
    if row.registration_id:
        participant_space(actor, makerspace_id, row.registration_id)
    else:
        if row.event.makerspace_id != makerspace_id:
            raise NotFound()
        require_active_account(actor, row.event.makerspace)
        memberships = MakerspaceMembership.objects.filter(user=actor, makerspace_id=makerspace_id)
        if memberships.exists() and not memberships.filter(status="active").exists():
            raise MemberPresenceRequired()
    require_read(row, actor)
    return row

"""Standing to reach an event's member-side commands at all (decisions 733, 1204).

Events have no membership dependency (INVARIANTS: Events, audience), so the gate is not "member of the space"
alone. A caller reaches the member routes of an event when they have STANDING there: any tie to the space
(membership, staff, organization or resource grant) or a participation row on this exact event (registration,
application, team seat or contributor role). An account with neither gets the NotFound a missing event gets,
before the body is read, so another space's member sees no difference between a real and an absent id.
Metadata only: it never reads encrypted answers.
"""
from django.http import Http404


def has_event_standing(actor, event):
    """Whether this account relates to the event's space or to the event itself."""
    from apps.accounts.tenant_refusal import has_standing
    if has_standing(actor, event.makerspace_id):
        return True
    from apps.events.contributions.models_roles import EventRoleAssignment
    from apps.events.models import EventRegistration, HackathonApplication, HackathonTeamMember
    return any(model.objects.filter(event_id=event.pk, member=actor).exists()
               for model in (EventRegistration, HackathonApplication, HackathonTeamMember, EventRoleAssignment))


def require_event_standing(actor, event):
    if not has_event_standing(actor, event):
        raise Http404
    return event

"""Requests-hub sources for event programmes: applications to admit and volunteer / mentor role applications.

Both are listed only on events the actor manages outright -- the space's MANAGE_EVENTS or an organizer
(`event_authority.events_for(actor, None, ...)` deliberately skips per-event staff grants): an assigned application
reviewer sees only their assigned rows on the event page, so a hub row would over-share for them. Each type keeps its
own capability: the admission engine (`events.hackathons` or `events.applications`) and each role's switch
(`events.volunteering`, `events.mentoring`, `events.hackathons`, as in `contributions.authority`).
"""

from apps.accounts import rbac
from apps.makerspaces.member_unit_scope import narrow_user_queryset
from apps.makerspaces.platform import feature_enabled, module_enabled

from .registry import Source, hub_row

A = rbac.Action
ROLE_SWITCH = {"volunteer": "events.volunteering", "mentor": "events.mentoring"}


def _managed_events(actor, space):
    from apps.events import event_authority
    from apps.events.models import Event

    return event_authority.events_for(actor, None, Event.objects.filter(makerspace=space))


def _admission_on(space):
    from apps.events.hackathons.admission_feature import admission_enabled

    return admission_enabled(space)


def _applications(actor, space, now):
    from apps.events.hackathons.admission_models import HackathonApplication

    from apps.events.hackathons.application_scope import narrow_applications

    rows = HackathonApplication.objects.filter(event__in=_managed_events(actor, space), state="submitted")
    return narrow_applications(rows, actor, space.pk).select_related("event", "member")


EVENT_APPLICATION = Source(
    key="event_application", area="events", statuses=("submitted",), status_field="state", created="submitted_at",
    available=lambda actor, space: (module_enabled(space, "events") and _admission_on(space)
                                    and rbac.can(actor, A.MANAGE_EVENTS, space.pk)),
    queryset=_applications, requester="member", search=("event__title",),
    project=lambda row, now: hub_row(EVENT_APPLICATION, row, title=row.event.title, status=row.state,
                                     created_at=row.submitted_at, requester=row.member, now=now, tab="events",
                                     filters={"event": row.event_id, "eventTab": "applications"}),
)


def _live_roles(space):
    from apps.events.contributions.models_roles import ROLES

    return [key for key, _label in ROLES if feature_enabled(space, ROLE_SWITCH.get(key, "events.hackathons"))]


def _role_applications(actor, space, now):
    from apps.events.contributions.models_roles import EventRoleAssignment

    rows = EventRoleAssignment.objects.filter(event__in=_managed_events(actor, space), state="applied",
                                              role__in=_live_roles(space))
    return narrow_user_queryset(rows, actor, space.pk, "member_id", "manage_events").select_related("event", "member")


ROLE_APPLICATION = Source(
    key="role_application", area="events", statuses=("applied",), status_field="state", created="submitted_at",
    available=lambda actor, space: (module_enabled(space, "events") and bool(_live_roles(space))
                                    and rbac.can(actor, A.MANAGE_EVENTS, space.pk)),
    queryset=_role_applications, requester="member", search=("event__title",),
    project=lambda row, now: hub_row(ROLE_APPLICATION, row, title=row.event.title, subtitle=row.role, status=row.state,
                                     created_at=row.submitted_at, requester=row.member, now=now, tab="events",
                                     filters={"event": row.event_id, "eventTab": "volunteers"}),
)

SOURCES = (EVENT_APPLICATION, ROLE_APPLICATION)

"""Requests-hub sources for events: registrations to approve, collaboration invitations to answer, and travel
support (reimbursement requests and claims) to review.

Event authority is wider than a tenant role: `event_authority.events_for` unions the space's MANAGE_EVENTS, the
organizers and the per-event staff grants holding the named permission, exactly as each event's own queue does.
Reimbursements use the same union as their own routes (`event_reimbursements.http.admin_event`): VIEW_FINANCE in
the space, or the `review_reimbursements` event permission.
"""

from django.db.models import Q
from django.db.models.functions import Coalesce

from apps.accounts import rbac
from apps.makerspaces.member_unit_scope import narrow_user_queryset
from apps.makerspaces.platform import module_enabled
from apps.payments.payout_session import own_payout_session

from .registry import Source, hub_row

A = rbac.Action


def _events(actor, space, permission):
    from apps.events import event_authority
    from apps.events.models import Event

    return event_authority.events_for(actor, permission, Event.objects.filter(makerspace=space))


def _registration_events(actor, space):
    from apps.events.event_permissions import MANAGE_REGISTRATIONS

    return _events(actor, space, MANAGE_REGISTRATIONS)


def _registrations(actor, space, now):
    from apps.events.models import EventRegistration

    rows = EventRegistration.objects.filter(
        event__in=_registration_events(actor, space).filter(ends_at__gte=now),
        status__in=("pending_approval", "waitlisted"))
    return narrow_user_queryset(rows, actor, space.pk, "member_id", "manage_events").select_related("event", "member")


def _registration_verbs(actor, space):
    return lambda row: ("approve", "reject") if row.status == "pending_approval" else ("reject",)


EVENT_REGISTRATION = Source(
    key="event_registration", area="events", statuses=("pending_approval", "waitlisted"),
    available=lambda actor, space: module_enabled(space, "events") and (
        rbac.can(actor, A.MANAGE_EVENTS, space.pk) or _registration_events(actor, space).exists()),
    queryset=_registrations, requester="member", due="event__starts_at", search=("event__title",),
    quick=("approve", "reject"), quick_statuses=("pending_approval", "waitlisted"), quick_for=_registration_verbs,
    project=lambda row, now: hub_row(EVENT_REGISTRATION, row, title=row.event.title, status=row.status,
                                     created_at=row.created_at, requester=row.member, due_at=row.event.starts_at,
                                     now=now, tab="events", filters={"event": row.event_id, "eventTab": "registrations"},
                                     version=row.version, answers=row.custom_answers),
)


def _invitations(actor, space, now):
    from apps.events.models import EventCollaborator

    rows = EventCollaborator.objects.filter(makerspace=space, status="invited",
                                            event__makerspace__enabled_modules__contains=["events"])
    return rbac.scope_by_action(actor, A.MANAGE_EVENTS, rows).select_related("event", "invited_by")


EVENT_COLLABORATION = Source(
    key="event_collaboration", area="events", statuses=("invited",),
    available=lambda actor, space: module_enabled(space, "events") and rbac.can(actor, A.MANAGE_EVENTS, space.pk),
    queryset=_invitations, requester="invited_by", search=("event__title",), staff_requester=(A.MANAGE_EVENTS,),
    project=lambda row, now: hub_row(EVENT_COLLABORATION, row, title=row.event.title, status=row.status,
                                     created_at=row.created_at, requester=row.invited_by, now=now,
                                     tab="events", filters={}),  # the inbox drawer has no URL param yet
)


def _reimbursement_events(actor, space):
    from apps.events.models import Event

    finance = rbac.scope_by_action(actor, A.VIEW_FINANCE, Event.objects.filter(makerspace=space))
    reviewers = _events(actor, space, "review_reimbursements")
    return Event.objects.filter(Q(pk__in=finance.values("pk")) | Q(pk__in=reviewers.values("pk")))


def _reimbursements_on(actor, space):
    return (module_enabled(space, "events") and module_enabled(space, "event_reimbursements") and (
        rbac.can(actor, A.VIEW_FINANCE, space.pk) or _events(actor, space, "review_reimbursements").exists()))


def _people(rows, actor, space):
    """The unit limit of the event's own travel-support lists (`event_reimbursements.person_scope`)."""
    action = A.VIEW_FINANCE if rbac.can(actor, A.VIEW_FINANCE, space.pk) else "manage_events"
    return narrow_user_queryset(rows, actor, space.pk, "member_id", action)


def _grant_requests(actor, space, now):
    from apps.event_reimbursements.models import GrantRequest

    rows = GrantRequest.objects.filter(
        event__in=_reimbursement_events(actor, space), state__in=("requested", "waitlisted"))
    return _people(rows, actor, space).select_related("event", "member").annotate(hub_created_at=Coalesce("submitted_at", "created_at"))


def _claims(actor, space, now):
    from apps.event_reimbursements.models import ReimbursementClaim

    rows = ReimbursementClaim.objects.filter(
        event__in=_reimbursement_events(actor, space), state__in=("submitted", "under_review"))
    return _people(rows, actor, space).select_related("event", "member").annotate(hub_created_at=Coalesce("submitted_at", "created_at"))


def _travel(source_ref, support):
    # DEEP-UX-2's `supportHref`: the event's travel-support section, its requests or claims list, and one claim.
    def project(row, now):
        filters = {"event": row.event_id, "eventTab": "reimbursements", "support": support}
        if support == "claims":
            filters["claim"] = row.pk
        return hub_row(source_ref(), row, title=row.event.title, status=row.state, created_at=row.hub_created_at,
                       requester=row.member, now=now, tab="events", filters=filters)
    return project


REIMBURSEMENT_REQUEST = Source(
    key="reimbursement_request", area="events", statuses=("requested", "waitlisted"), status_field="state",
    available=_reimbursements_on, queryset=_grant_requests, project=_travel(lambda: REIMBURSEMENT_REQUEST, "requests"),
    created="hub_created_at", requester="member", search=("event__title",),
    session=own_payout_session,
)

REIMBURSEMENT_CLAIM = Source(
    key="reimbursement_claim", area="events", statuses=("submitted", "under_review"), status_field="state",
    available=_reimbursements_on, queryset=_claims, project=_travel(lambda: REIMBURSEMENT_CLAIM, "claims"),
    created="hub_created_at", requester="member", search=("event__title",),
    session=own_payout_session,
)

SOURCES = (EVENT_REGISTRATION, EVENT_COLLABORATION, REIMBURSEMENT_REQUEST, REIMBURSEMENT_CLAIM)

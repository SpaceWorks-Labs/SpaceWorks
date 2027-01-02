"""Requests-hub sources for people: membership applications, staff-invitation leads, data-erasure requests and
volunteer hours (an empty `title` means the client shows the type name). Every type needs MANAGE_MEMBERS plus
the same membership switch its own staff route answers to (`staff_space` = module `membership` +
`membership.<feature>`), and rows go through `rbac.scope_by_action`.
Membership applications are also narrowed to the actor's member units, like the Members > Requests list.

None offers an inline decision: approving a member needs a role choice and recent re-authentication, and an
erasure or volunteer decision has no bulk route, so the row opens the Members page that decides it.
"""

from apps.accounts import rbac
from apps.makerspaces.member_unit_scope import allowed_user_ids, narrow_by_unit_lookup, narrow_user_queryset
from apps.makerspaces.membership_features import membership_feature_on
from apps.makerspaces.platform import module_enabled

from .registry import Source, hub_row

A = rbac.Action
# Decision 975: also the applications that wait on the applicant (form due, changes asked) or on a staff hold.
APPLICATION_STATES = ("requested", "awaiting_vouches", "awaiting_payment", "changes_requested",
                      "accepted_awaiting_form", "held")


def _members(actor, space):
    return rbac.can(actor, A.MANAGE_MEMBERS, space.pk)


def _scoped(actor, queryset):
    return rbac.scope_by_action(actor, A.MANAGE_MEMBERS, queryset)


def _applications(actor, space, now):
    from apps.makerspaces.models import MembershipRequest

    rows = _scoped(actor, MembershipRequest.objects.filter(makerspace=space, kind="request", state__in=APPLICATION_STATES))
    return narrow_by_unit_lookup(rows, actor, space.pk, "unit_choice__unit__path", A.MANAGE_MEMBERS).select_related("user")


MEMBERSHIP_APPLICATION = Source(
    key="membership_application", area="people", statuses=APPLICATION_STATES, status_field="state",
    available=lambda actor, space: module_enabled(space, "membership") and _members(actor, space),
    queryset=_applications, requester="user", due="expires_at",
    project=lambda row, now: hub_row(MEMBERSHIP_APPLICATION, row, title="",
                                     status=row.state, created_at=row.created_at, requester=row.user,
                                     due_at=row.expires_at, now=now, tab="members",
                                     filters={"section": "requests", "requestId": row.pk}),
)

INVITATION_REQUEST = Source(
    key="invitation_request", area="people", statuses=("pending",), title_is_pii=True,
    available=lambda actor, space: (module_enabled(space, "membership") and _members(actor, space)
                                    # A lead belongs to no unit, so the list refuses a unit-limited reader.
                                    and allowed_user_ids(actor, space.pk, A.MANAGE_MEMBERS) is None),
    queryset=lambda actor, space, now: _invitation_leads(actor, space),
    project=lambda row, now: hub_row(INVITATION_REQUEST, row, title=row.name, status=row.status,
                                     created_at=row.created_at, now=now, tab="members", filters={"section": "requests"}),
)


def _invitation_leads(actor, space):
    from apps.makerspaces.models import InvitationRequest

    return _scoped(actor, InvitationRequest.objects.filter(makerspace=space, status="pending"))


def _erasures(actor, space, now):
    from apps.makerspaces.models import MembershipErasureRequest

    rows = _scoped(actor, MembershipErasureRequest.objects.filter(makerspace=space, status="requested"))
    return narrow_by_unit_lookup(rows, actor, space.pk, "membership__unit_assignment__unit__path",
                                 A.MANAGE_MEMBERS).select_related("membership__user", "holder")


ERASURE_REQUEST = Source(
    key="erasure_request", area="people", statuses=("requested",),
    available=lambda actor, space: membership_feature_on(space, "erasure") and _members(actor, space),
    queryset=_erasures, requester="membership__user",
    project=lambda row, now: hub_row(ERASURE_REQUEST, row, title="", status=row.status,
                                     created_at=row.created_at, requester=row.person, now=now,
                                     tab="members", filters={"section": "tools"}),
)


def _hours(actor, space, now):
    from apps.makerspaces.models import VolunteerHourEntry

    rows = _scoped(actor, VolunteerHourEntry.objects.filter(makerspace=space, status="pending"))
    return narrow_user_queryset(rows, actor, space.pk, "member_id", A.MANAGE_MEMBERS).select_related("member")


VOLUNTEER_HOURS = Source(
    key="volunteer_hours", area="people", statuses=("pending",),
    available=lambda actor, space: membership_feature_on(space, "volunteer_credit") and _members(actor, space),
    queryset=_hours, requester="member",
    project=lambda row, now: hub_row(VOLUNTEER_HOURS, row, title="", status=row.status,
                                     created_at=row.created_at, requester=row.member, now=now,
                                     tab="members", filters={"section": "volunteering"}),
)


def _card_designs(actor, space, now):
    """Decision 945: designs waiting for APPROVE_CARD_DESIGNS, only in domains whose switch is on (`domain_on`)."""
    from django.db.models import OuterRef, Prefetch, Subquery
    from django.db.models.functions import Coalesce

    from apps.card_designs.approval import can_approve
    from apps.card_designs.models import CardDesign, CardDesignApproval
    from apps.card_designs.switches import domain_on

    domains = [value for value in CardDesign.Domain.values if domain_on(space, value)]
    rows = rbac.scope_by_action(actor, A.APPROVE_CARD_DESIGNS, CardDesign.objects.filter(
        makerspace=space, status=CardDesign.Status.PENDING_APPROVAL, domain__in=domains, archived_at__isnull=True))
    # An organisation's default is decided by who approves in every space it owns; one per organisation at most.
    rows = rows.exclude(pk__in=[design.pk for design in rows.filter(organization__isnull=False)
                                if not can_approve(actor, design)])
    asks = CardDesignApproval.objects.filter(decision="pending").order_by("-created_at", "-pk")
    requested_at = Subquery(asks.filter(design_id=OuterRef("pk")).values("created_at")[:1])
    return rows.annotate(hub_created_at=Coalesce(requested_at, "updated_at")).prefetch_related(
        Prefetch("approvals", queryset=asks.select_related("requested_by"), to_attr="pending_asks"))


def _design_link(design):
    if design.event_id:
        return "events", {"event": design.event_id}
    return "cards", {"cardsTab": {"staff_cards": "staff", "id_programme": "programmes"}.get(design.domain, "design")}


def _design_row(design, now):
    ask = design.pending_asks[0] if design.pending_asks else None
    tab, filters = _design_link(design)
    return hub_row(CARD_DESIGN, design, title=design.name, status=design.status, now=now, tab=tab, filters=filters,
                   created_at=design.hub_created_at, requester=ask.requested_by if ask else None)


CARD_DESIGN = Source(
    key="card_design", area="people", statuses=("pending_approval",), created="hub_created_at",
    available=lambda actor, space: rbac.can(actor, A.APPROVE_CARD_DESIGNS, space.pk),
    queryset=_card_designs, project=_design_row, search=("name",), staff_requester=(A.APPROVE_CARD_DESIGNS,),
)

SOURCES = (MEMBERSHIP_APPLICATION, INVITATION_REQUEST, ERASURE_REQUEST, VOLUNTEER_HOURS, CARD_DESIGN)

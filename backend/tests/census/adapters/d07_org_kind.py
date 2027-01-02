"""Organization-derived authority for the D07 role census (decision 1064; docs/INVARIANTS.md "Organization accounts").

Organization routes are not decided by a tenant ROLE: `OrganizationMembership.governance_actions`
(`manage_organization_profile`, `manage_organization_members`) and the platform superadmin decide, resolved by
`organizations/access.py` and `organizations/governance.py`. The role matrix's twelve catalogue roles are all OUTSIDERS to an
organization (a Space Manager of a linked makerspace holds no governance seat: "Org grants confer ACTIONS, never IDENTITY"),
so a row here is a `Req` and the actors are organization actors, not catalogue roles.

A `Req(kind, actions, ...)`:
* `list`       - any live account: the visible set is the actor's own organizations (a superadmin sees all);
* `person`     - an active, member-kind account (`governance.member_account`); the platform superadmin is not a person;
* `superadmin` - `services_console.require_superadmin`: everyone else is 403 `permission_denied`;
* `object`     - the organization must be visible to the actor (member of it, or superadmin) else 404 `not_found`;
* `govern`     - `object`, then every action in `actions` held through `governance.actions_for` (403 otherwise);
* `govern_any` - `object`, then ANY action in `actions` held (404 `not_found` otherwise: lane B hours bank and ledger);

Two gates precede the row (read from the live refusals, `accounts/surface_policy.py` + `IsActiveStaff`):

* a NATIVE session is refused every organization route: "Native member sessions cannot use delegated authority" (403
  `permission_denied`), the superadmin excluded because a platform account cannot hold a member device grant (the
  `accounts_guard_device_context` trigger refuses it) so there is no native superadmin session to probe (`verdict` is None);
* on the browser, the `admin/` routes (`IsActiveStaff`) need standing: a staff role OR a governance seat in SOME organization
  (`governance.has_any_governance`) OR the superadmin. An account with neither (a plain member of the organization, a stranger)
  is refused 403 "A staff role in this makerspace is required" before the row; a governor of ANOTHER organization has standing
  and gets the row's `object` 404. The `auth/` self-service routes (`person`) have no such gate.
"""
from dataclasses import dataclass

SUPER, GOV_ALL, GOV_PROFILE, GOV_MEMBERS, MEMBER, OUTSIDER, OTHER_GOV = (
    "superadmin", "governor", "profile_governor", "members_governor", "plain_member", "outsider", "other_org_governor")
ACTORS = (SUPER, GOV_ALL, GOV_PROFILE, GOV_MEMBERS, MEMBER, OUTSIDER, OTHER_GOV)
BOTH = frozenset({"manage_organization_profile", "manage_organization_members"})
HELD = {SUPER: BOTH, GOV_ALL: BOTH, GOV_PROFILE: frozenset({"manage_organization_profile"}),
        GOV_MEMBERS: frozenset({"manage_organization_members"}), MEMBER: frozenset(), OUTSIDER: frozenset(),
        OTHER_GOV: frozenset()}  # held in the TARGET organization; OTHER_GOV governs a different one
STANDING = frozenset({SUPER, GOV_ALL, GOV_PROFILE, GOV_MEMBERS, OTHER_GOV})  # passes the `admin/` surface gate
PROFILE, MEMBERS = "manage_organization_profile", "manage_organization_members"
GRANTED = GOV_ALL  # the actor whose membership carries `granted_actions` (round 14 lane D: org analytics)
REFUSED, HIDDEN = (403, "permission_denied"), (404, "not_found")


@dataclass(frozen=True)
class Req:
    kind: str
    actions: tuple = ()
    person: bool = False  # the handler also needs `governance.member_account`: the platform superadmin is refused 403
    tenant_path: bool = False  # the URL names a makerspace: an actor with no standing there is 404 (593), not the route's 403


MOD = "apps.organizations."
CONTRACTS = {
    (MOD + "views_admin.OrganizationListView", "GET"): Req("list"),
    (MOD + "views_admin.OrganizationListView", "POST"): Req("superadmin"),
    (MOD + "views_admin.OrganizationDetailView", "GET"): Req("object"),
    (MOD + "views_admin.OrganizationDetailView", "PATCH"): Req("govern", (PROFILE,)),
    (MOD + "views_admin.OrganizationDetailView", "DELETE"): Req("govern", (MEMBERS, PROFILE)),
    (MOD + "views_admin.OrganizationMembershipListView", "GET"): Req("govern", (MEMBERS,)),
    (MOD + "views_admin.OrganizationInvitationListCreateView", "GET"): Req("govern", (MEMBERS,)),
    (MOD + "views_admin.OrganizationInvitationListCreateView", "POST"): Req("govern", (MEMBERS,)),
    (MOD + "views_admin.OrganizationInvitationRevokeView", "DELETE"): Req("govern", (MEMBERS,)),
    (MOD + "views_governance.OrganizationMembershipDetailView", "PATCH"): Req("govern", (MEMBERS,)),
    (MOD + "views_review.OrganizationReviewQueueView", "GET"): Req("superadmin"),
    (MOD + "views_review.OrganizationReviewView", "GET"): Req("govern", (PROFILE,)),
    (MOD + "views_review.OrganizationReviewView", "POST"): Req("superadmin"),
    (MOD + "views_review.OrganizationResubmitView", "POST"): Req("govern", (PROFILE,)),
    (MOD + "views_review.OrganizationMemberRollupView", "GET"): Req("govern", (MEMBERS,)),
    (MOD + "views_self_service.OrganizationSelfServiceView", "GET"): Req("person"),
    (MOD + "views_self_service.OrganizationSelfServiceView", "POST"): Req("person"),
    # Lane B (bookings): `views_organization_hours_org.admin_organization` = visible organization, then ANY governance action
    # (`governance.actions_for` non-empty) else NotFound; the read-only hours bank and ledger of the actor's own organization.
    ("apps.bookings.views_organization_hours_org.OrganizationOwnHoursBankView", "GET"): Req("govern_any", (PROFILE, MEMBERS)),
    ("apps.bookings.views_organization_hours_org.OrganizationOwnHoursLedgerView", "GET"): Req(
        "govern_any", (PROFILE, MEMBERS), tenant_path=True),
    # Round 14 lane C. `OrganizationEmailSenderView`: `_organization(...)` (visible) then `require_governance(PROFILE)` (PUT:
    # `update_sender`). Hosting invitations (`hosting_requests.authority.require_organization_reader` /
    # `resolve_organization_inviter`): the organization is visible, the actor must be a MEMBER account (the superadmin is
    # refused 403) and hold manage_organization_members.
    ("apps.integrations.org_sender_views.OrganizationEmailSenderView", "GET"): Req("govern", (PROFILE,)),
    ("apps.integrations.org_sender_views.OrganizationEmailSenderView", "PUT"): Req("govern", (PROFILE,)),
    ("apps.hosting_requests.views_staff.OrganizationHostingInvitationsView", "GET"): Req("govern", (MEMBERS,), True),
    ("apps.hosting_requests.views_staff.OrganizationHostingInvitationsView", "POST"): Req("govern", (MEMBERS,), True),
    ("apps.hosting_requests.views_staff.OrganizationHostingInvitationCancelView", "POST"): Req("govern", (MEMBERS,), True),
    # Round 14 lane D. Insights: `_organization` (404 when not visible) then `governance.actions_for` must be non-empty, else
    # PermissionDenied (403), unlike lane B's NotFound.
    ("apps.events.programme.views_insights.OrganizationEventInsightsView", "GET"): Req("govern_some"),
    # Org analytics: the actor's ACTIVE membership must carry the report's action in `granted_actions` (not a governance
    # seat); every other caller with standing is a uniform 404 (`views_org_reports._organization_for_report`).
    ("apps.operations.views_org_reports.OrganizationAnalyticsView", "GET"): Req("granted", ("view_audit",)),
}


def contract_for(op):
    cls = op.cls
    return CONTRACTS.get((cls.__module__ + "." + cls.__qualname__, op.method)) if cls else None


def is_org_derived(op):
    return contract_for(op) is not None


def verdict(req, actor, transport):
    """`admitted`, a refusal `(status, code)`, or None when the actor is outside the row's domain (not asserted)."""
    if transport == "native":
        return None if actor == SUPER else REFUSED
    if req.kind == "person":
        return None if actor == SUPER else "admitted"
    if actor not in STANDING:
        return HIDDEN if req.tenant_path else REFUSED  # the IsActiveStaff surface gate, before any row
    if req.kind == "list":
        return "admitted"
    if req.kind == "superadmin":
        return "admitted" if actor == SUPER else REFUSED
    if req.kind == "granted":
        return "admitted" if actor == GRANTED else HIDDEN
    if actor == OTHER_GOV:
        return HIDDEN  # standing, but the organization is not visible to it
    if actor == SUPER and req.person:
        return REFUSED  # visible to the superadmin, but a platform account is not a member account (hosting invitations)
    if req.kind == "govern_any":  # lane B: ANY one of the listed actions; a visible organization with none held is NotFound
        return "admitted" if set(req.actions) & HELD[actor] else HIDDEN
    if req.kind == "govern_some" and actor != SUPER:  # lane D: a visible organization with no governance seat is 403
        return "admitted" if HELD[actor] else REFUSED
    if req.kind == "object" or actor == SUPER:
        return "admitted"
    return "admitted" if set(req.actions) <= HELD[actor] else REFUSED

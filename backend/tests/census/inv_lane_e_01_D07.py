"""D07 inventory lane E: builders, facts and exports for makerspaces, organizations, hardware_requests, shop, apiclients
and payments_rail. Importing this module never touches the database.

Member-area routes (`/api/v1/member/...`) refuse a caller who holds only a STAFF-track row ("An active membership is required",
`active_member_memberships` reads the community track). The census actor is a staff account, so the builder below gives that
same person their community membership through the one row-locked writer production uses
(`membership_activation._activate_membership`), never by inserting an `active` row.
"""
MEMBER_PREFIXES = ("/api/v1/member/",)
# Routes that refuse an existing member by design (a pass is for NON-members, the join prefill is for people who are not yet in).
ADMISSION_ROUTES = frozenset({"member-admission", "member-admission-cancel", "member-admission-export", "member-admission-form"})
NON_MEMBER_ROUTES = frozenset({"member-day-pass-purchase", "member-join-prefill"}) | ADMISSION_ROUTES


# Public-path hardware routes whose guard is `require_active_member*` (an active COMMUNITY membership), not an open submit.
MEMBER_ROUTE_NAMES = frozenset({"contextual-request-self", "public-tool-checklist", "public-tool-checkout",
                                "public-tool-evidence-url", "public-tool-return", "request-submit"})


def short_name(operation):
    """The URL name without its app namespace (`hardware_requests:request-submit` -> `request-submit`)."""
    return operation.name.split(":")[-1]


def _member_route(operation):
    name = short_name(operation)
    return (operation.path.startswith(MEMBER_PREFIXES) or name in MEMBER_ROUTE_NAMES) and name not in NON_MEMBER_ROUTES


def community_member(operation, world):
    """The census actor is also an active COMMUNITY member of the home space (Member role, real activation)."""
    if not _member_route(operation):
        return {}
    from apps.makerspaces.models import MakerspaceMembership, MakerspaceRole
    if not MakerspaceMembership.objects.filter(makerspace=world.space, user=world.actor, status="active").exists():
        from apps.makerspaces.membership_activation import _activate_membership
        from apps.tenant_migration.gate_runtime import boundary_tenant_write
        role = MakerspaceRole.objects.get(makerspace=world.space, slug="member")
        with boundary_tenant_write(world.space.pk):
            _activate_membership(world.actor, world.space, world.actor, role, source="manual")
    # The census harness's own key for the community row (`d07_model_rules.holder_membership`): later `local_row` constructors reuse it.
    world.objects["makerspaces.MakerspaceMembership:community"] = MakerspaceMembership.objects.get(
        makerspace=world.space, user=world.actor)
    return {}


# route name -> models whose production-shaped census row (`local_row`) the route needs before its home control is admitted:
# a list control over an empty result has no result witness, and an own-row route answers 404 until the row exists.
ENSURE_ROWS = {
    "member-card": ("makerspaces.MemberCard",), "member-card-photo": ("makerspaces.MemberCard",),
    "member-card-photo-from-profile": ("makerspaces.MemberCard",), "member-card-preview": ("makerspaces.MemberCard",),
    "member-day-passes": ("makerspaces.DayPassProduct",), "public-day-passes": ("makerspaces.DayPassProduct",),
    "member-erasure-requests": ("makerspaces.MembershipErasureRequest",),
    "member-membership-history": ("makerspaces.MembershipTerm",),
    "member-profile-achievements": ("makerspaces.ProfileAchievement",),
    "member-sponsored-guests": ("makerspaces.GuestPass",),
    "member-volunteer-credits": ("makerspaces.VolunteerCredit",), "member-volunteer-hours": ("makerspaces.VolunteerHourEntry",),
    "public-membership-plans": ("makerspaces.MembershipPlan",),
    "member-guardian-consents": ("makerspaces.GuardianConsentTerms", "makerspaces.MinorProfile"),
    "member-admission-export": ("makerspaces.MembershipRequest",),
    "member-loan-waitlist": ("hardware_requests.LoanWaitlistEntry",),
    "member-shop-order": ("shop.ShopOrder",), "member-shop-order-cancel": ("shop.ShopOrder",),
    "member-shop-orders": ("shop.ShopOrder",), "admin-shop-movements": ("shop.ShopStockMovement",),
    "direct-loans": ("hardware_requests.PublicToolLoan",),
}


def ensure_rows(operation, world):
    labels = ENSURE_ROWS.get(short_name(operation), ())
    if operation.method == "POST" and short_name(operation) in {"member-erasure-requests", "member-loan-waitlist"}:
        return {}  # the POST creates the row itself: an existing open one would refuse it
    if not labels:
        return {}
    from django.apps import apps
    from tests.census.adapters.d07_models import local_row
    for label in labels:
        row = local_row(apps.get_model(label), world)
        if label == "hardware_requests.PublicToolLoan" and row.source != "admin_direct":
            type(row).objects.filter(pk=row.pk).update(source="admin_direct")  # the list shows ADMIN_DIRECT handouts only
        if label == "shop.ShopOrder" and row.buyer_id != world.actor.pk:
            type(row).objects.filter(pk=row.pk).update(buyer=world.actor)  # identity of the buyer only; the status stays HELD (open)
            row.refresh_from_db()
    return {}


ORG_ADMIN = "/api/v1/admin/organizations/<int:pk>"
ORG_INVITATION = "/api/v1/admin/organization-invitations/<int:pk>/"
ORG_LEAVE = "/api/v1/member/organizations/<int:pk>/leave/"


def _person(username):
    from apps.accounts.models import User
    row = User.objects.filter(username=username).first()
    if row is None:
        row = User.objects.create_user(username=username, email=username + "@example.test", display_name=username,
                                       access_status=User.AccessStatus.ACTIVE, role="requester")
    return row


def _organization(world, *, governs=True):
    """The home organization of the census actor (`local_row`), with the actor seated through the shape
    `services_self_service.create_self_service` writes: both governance actions, or a plain member seat."""
    from apps.organizations import governance
    from apps.organizations.models import Organization, OrganizationMembership
    from tests.census.adapters.d07_models import local_row
    organization = local_row(Organization, world)
    actions = sorted(governance.GOVERNANCE_ACTIONS) if governs else []
    seat, made = OrganizationMembership.objects.get_or_create(
        organization=organization, user=world.actor,
        defaults={"governance_actions": actions, "granted_actions": [], "created_by": world.actor})
    if not made and list(seat.governance_actions) != actions:  # never re-save an unchanged seat: its `updated_at` is the leave route's version
        OrganizationMembership.objects.filter(pk=seat.pk).update(governance_actions=actions, granted_actions=[])
    return organization


def organization(operation, world):
    """Organization routes decide by OrganizationMembership (never by a tenant role): the actor governs the home
    organization; a foreign organization (the away world's row) is one the actor holds no seat in."""
    path = operation.path
    if path.startswith(ORG_LEAVE):
        organization = _organization(world, governs=False)
        from apps.organizations.models import OrganizationMembership
        OrganizationMembership.objects.get_or_create(
            organization=organization, user=_person("d07-e-org-governor"),
            defaults={"governance_actions": ["manage_organization_profile", "manage_organization_members"], "granted_actions": []})
        return {"pk": organization.pk}
    if not (path.startswith(ORG_ADMIN) or path.startswith(ORG_INVITATION)):
        return {}
    organization = _organization(world)
    if path.startswith(ORG_INVITATION):
        from apps.organizations import services_invitations
        invitation = organization.invitations.filter(revoked_at__isnull=True, redeemed_at__isnull=True).first()
        if invitation is None:
            invitation, _raw = services_invitations.create_invitation(
                organization, actor=world.actor, governance_actions=[], granted_actions=[])
        return {"pk": invitation.pk}
    bindings = {"pk": organization.pk}
    if "<int:membership_id>" in path:
        from apps.organizations.models import OrganizationMembership
        mate, _ = OrganizationMembership.objects.get_or_create(
            organization=organization, user=_person("d07-e-org-mate"), defaults={"governance_actions": [], "granted_actions": []})
        bindings["membership_id"] = mate.pk
    return bindings


def admission_request(operation, world):
    """The applicant's own open admission request, made by `request_membership` (the applicant is not a member yet)."""
    if short_name(operation) not in ADMISSION_ROUTES:
        return {}
    from django.utils import timezone
    from apps.accounts.models import User
    from apps.makerspaces.models import MembershipRequest
    if world.actor.email_verified_at is None:  # the applicant guard wants a verified email (`_eligible_user`)
        User.objects.filter(pk=world.actor.pk).update(email_verified_at=timezone.now())
        world.actor.email_verified_at = timezone.now()
    row = MembershipRequest.objects.filter(makerspace=world.space, user=world.actor).order_by("-pk").first()
    if row is None:
        from apps.makerspaces.membership_admission import request_membership
        from apps.tenant_migration.gate_runtime import boundary_tenant_write
        with boundary_tenant_write(world.space.pk):
            request_membership(world.actor, world.space)
        row = MembershipRequest.objects.filter(makerspace=world.space, user=world.actor).order_by("-pk").first()
    if row is None:
        from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
        raise UnsupportedAdapter("request_membership left no open request (the space admits openly)")
    world.objects["makerspaces.MembershipRequest"] = row
    return {"request_id": row.pk} if "<int:request_id>" in operation.path else {}


def oauth_registration(world):
    """An OAuth application registered for the home space, written like `OAuthAppListCreateView.post`."""
    from oauth2_provider.generators import generate_client_secret
    from oauth2_provider.models import get_application_model
    from apps.apiclients.models_tokens import OAuthAppRegistration
    row = OAuthAppRegistration.objects.filter(makerspace=world.space).first()
    if row is None:
        Application = get_application_model()
        application = Application.objects.create(
            name="D07 app", client_type="confidential", authorization_grant_type=Application.GRANT_AUTHORIZATION_CODE,
            redirect_uris="https://d07-census.example.test/callback", client_secret=generate_client_secret(), user=None,
            skip_authorization=False, algorithm=Application.NO_ALGORITHM)
        row = OAuthAppRegistration.objects.create(application=application, makerspace=world.space,
                                                  allowed_scopes=[], is_active=True, created_by=world.actor)
    return row


def api_credentials(operation, world):
    """Credentials of the census person: the OAuth registration (URL id = application id), a connection consent, a personal token."""
    name = short_name(operation)
    if name == "admin-oauth-app":
        row = oauth_registration(world)
        world.objects["apiclients.OAuthAppRegistration"] = row
        return {"pk": row.application_id}
    if name == "auth-connected-app-revoke" or operation.path.startswith("/api/v1/auth/connected-apps/"):
        from apps.apiclients.models_tokens import OAuthConsent
        application = oauth_registration(world).application
        OAuthConsent.objects.get_or_create(user=world.actor, application=application, defaults={"scopes": []})
        return {"application_id": application.pk}
    if operation.path.startswith("/api/v1/auth/access-tokens/"):
        from apps.apiclients.models_tokens import PersonalAccessToken
        row = PersonalAccessToken.objects.filter(user=world.actor).first()
        if row is None:
            row, _raw = PersonalAccessToken.issue(user=world.actor, name="D07 token", scopes=["account:read"],
                                                  makerspace=None, days=30, mfa_claims={})
        world.objects["apiclients.PersonalAccessToken"] = row
        return {"pk": row.pk}
    return {}


UPLOAD_TYPE = {"member-card-photo": "POST", "member-profile-image": "POST"}


def upload_facts(operation, world):
    """A presign names an image content type the route accepts (`EVIDENCE_ALLOWED_MIME`-style png), not a sampled string."""
    if UPLOAD_TYPE.get(short_name(operation)) == operation.method:
        return {"content_type": "image/png", "size": 1000}
    if short_name(operation) == "admin-oauth-app" and operation.method == "PATCH":
        return {"redirect_uris": ["https://d07-census.example.test/callback"]}
    if short_name(operation) == "admin-lost-found-claim":
        return {"claimed_by_name": "D07 person"}
    if short_name(operation) == "member-loan-waitlist" and operation.method == "POST":
        from apps.inventory.models import InventoryProduct
        from tests.census.adapters.d07_models import local_row
        product = local_row(InventoryProduct, world)
        return {"product_id": product.pk, "quantity": 1}
    return {}


PRESENCE_ROUTES = frozenset({"member-sponsored-guests", "public-tool-checklist", "public-tool-checkout", "public-tool-evidence-url", "public-tool-return",
                             "request-submit"})


def presence_session(operation, world):
    """These routes need an open presence session: staff record the census member's arrival (`staff_check_in`, no geofence)."""
    if short_name(operation) not in PRESENCE_ROUTES:
        return {}
    from apps.presence.models import PresenceSession
    if not PresenceSession.objects.filter(makerspace=world.space, member=world.actor, ended_at__isnull=True).exists():
        from apps.presence.services import staff_check_in
        from apps.tenant_migration.gate_runtime import boundary_tenant_write
        with boundary_tenant_write(world.space.pk):
            staff_check_in(world.actor, world.actor, world.space, 60)
    return {}


BUILDERS = [community_member, ensure_rows, organization, admission_request, api_credentials, presence_session]
FACTS = [upload_facts]


# Obligation 4 and 2: the request-input relation proven by `test_inv_lane_e_01_D07.test_relation_input_conceals_a_foreign_and_missing_id`.
RUNTIME_RELATIONS = {("apps.makerspaces.serializers_admission.AdmissionSettingsSerializer", "default_plan")}


def _declarations():
    from apps.makerspaces.serializers_admission import AdmissionSettingsSerializer
    from tests.census.inv_relations_D07 import declarations_of
    return declarations_of(AdmissionSettingsSerializer, "default_plan")


RELATED_DECLARATIONS = _declarations()


# Obligation 3, reviewed N/A: resolver-internal reads. The origin-scope resolver compares the named space with the caller's
# selected makerspace and refuses a mismatch (uniform refusal, decision 625); the value selects no object.
SOURCE_INPUT_EXEMPTIONS = {
    ("apps/makerspaces/origin_scope_routes.py", 144, "makerspace_id"):
        "resolver-internal read: the body-scoped space id is compared with the selected makerspace by the origin-scope resolver, which refuses a mismatch; selects no object",
    ("apps/makerspaces/origin_scope_routes.py", 221, "makerspace_id"):
        "resolver-internal read: a pinned space id bounds the QR payload lookup and is compared with the selected makerspace by the origin-scope resolver; selects no object",
}


PROOF = "tests/census/test_inv_lane_e_01_D07.py::test_scalar_id_read_gives_foreign_and_missing_the_same_answer[%s]"
SOURCE_INPUT_HTTP_CASES = {
    ("apps/hardware_requests/direct_loan_views.py", 75, "id"): PROOF % "browser-direct-loans:id",
    ("apps/shop/views_staff_catalogue.py", 148, "variant_id"): PROOF % "browser-admin-shop-movements:variant_id",
    ("apps/shop/views_staff_catalogue.py", 149, "variant_id"): PROOF % "native-admin-shop-movements:variant_id",
}


# Reviewed answer pairs (decision 1095): a pk under a tenant-scoped path is looked up INSIDE the checked space, so a foreign or missing id is
# the same typed 404 on BOTH transports (concealment); the generic oracle expects the native tenant 403 only for the tenant selector itself.
# {(operation key, selector, transport): ((status, code), "file:line of the concealing lookup")}. Read by the integrator's hook.
_LF = "/api/v1/admin/makerspaces/<int:makerspace_id>/lost-found/<int:pk>"
SLOT_ORACLE_OVERRIDES = {
    (("admin-lost-found-item", "PATCH", _LF), "pk", "native"): ((404, "not_found"), "apps/makerspaces/lost_found_services.py:45"),
    (("admin-lost-found-dispose", "POST", _LF + "/dispose"), "pk", "native"): ((404, "not_found"), "apps/makerspaces/lost_found_services.py:45"),
    (("admin-showcase-hide", "DELETE", "/api/v1/admin/makerspaces/<int:makerspace_id>/showcase/hides/<int:pk>"), "pk", "native"):
        ((404, "not_found"), "apps/makerspaces/showcase_views_space.py:215"),
    # an organization without a seat and an unknown one are refused alike, on both transports
    **{(("organization-public-page-revisions", "GET", ORG_ADMIN + "/public-page/revisions/"), "pk", transport):
       ((403, "permission_denied"), "apps/makerspaces/public_page_authority.py:_organization") for transport in ("browser", "native")},
}


# `inv_record_D07` pins every passing case of this probe file as a slot (id `name@@METHOD@@path@@slot`).
PIN_TESTS = {"test_inv_lane_e_02_D07.py": "slots"}

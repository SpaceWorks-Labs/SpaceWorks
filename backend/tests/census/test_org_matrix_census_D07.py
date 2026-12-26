"""D07 organization matrix (decision 1064): organization routes decided by OrganizationMembership authority, over HTTP.

`adapters/d07_org_kind.CONTRACTS` is the reviewed table (read from `organizations/access.py`, `governance.py` and each view /
service); this module runs every row for the six organization actors (superadmin, governor, profile-only governor,
members-only governor, plain member, outsider) on the browser transport and on a native device session.

Admitted -> the declared success status. Refused -> exactly the row's (status, code) with no domain write and no audit row
(`no_domain_writes`). The coverage guard (`test_roles_census_D07`) credits `ORG_MATRIX_CASES`, so an organization operation
without a row stays a named gap. Requests are built by hand (`BUILDERS`): organization routes are addressed by an organization
id the shared factory cannot choose, and the three review states each need their own organization.
"""
import pytest
from django.db import transaction

from tests.census.adapters import d07_org_kind as kind
from tests.census.inventory_census_D07 import answer, clients_for, operations, send, staff
from tests.census.fixtures_census_D02 import seed_context
from tests.census.adapters.d07_org_builders_r14c import R14C_BUILDERS

pytestmark = [pytest.mark.django_db, pytest.mark.area_auth, pytest.mark.area_tenancy]
ORG_MATRIX_CASES = frozenset(op.key for op in operations() if staff(op) and kind.is_org_derived(op))
MOD = "apps.organizations."
# (class path, verb) -> (organization state, success status, body factory(world) -> dict, path bindings factory(world))
BUILDERS = {
    (MOD + "views_admin.OrganizationListView", "GET"): ("main", 200, None, None),
    (MOD + "views_admin.OrganizationListView", "POST"): (
        "main", 201, lambda w: {"name": "D07 Org", "slug": "d07-org-new"}, None),
    (MOD + "views_admin.OrganizationDetailView", "GET"): ("main", 200, None, None),
    (MOD + "views_admin.OrganizationDetailView", "PATCH"): ("main", 200, lambda w: {"description": "D07 census"}, None),
    (MOD + "views_admin.OrganizationDetailView", "DELETE"): ("main", 204, None, None),
    (MOD + "views_admin.OrganizationMembershipListView", "GET"): ("main", 200, None, None),
    (MOD + "views_admin.OrganizationInvitationListCreateView", "GET"): ("main", 200, None, None),
    (MOD + "views_admin.OrganizationInvitationListCreateView", "POST"): (
        "main", 201, lambda w: {"governance_actions": [], "granted_actions": [], "expires_in_days": 7}, None),
    (MOD + "views_admin.OrganizationInvitationRevokeView", "DELETE"): (
        "main", 204, None, lambda w: {"pk": w.invitation.pk}),
    (MOD + "views_governance.OrganizationMembershipDetailView", "PATCH"): (
        "main", 200, lambda w: {"status": "active"},
        lambda w: {"pk": w.orgs["main"].pk, "membership_id": w.plain_membership.pk}),
    (MOD + "views_review.OrganizationReviewQueueView", "GET"): ("main", 200, None, None),
    (MOD + "views_review.OrganizationReviewView", "GET"): ("main", 200, None, None),
    (MOD + "views_review.OrganizationReviewView", "POST"): ("pending", 200, lambda w: {"decision": "approve"}, None),
    (MOD + "views_review.OrganizationResubmitView", "POST"): ("changes", 200, lambda w: {"note": "D07"}, None),
    (MOD + "views_review.OrganizationMemberRollupView", "GET"): ("main", 200, None, None),
    ("apps.bookings.views_organization_hours_org.OrganizationOwnHoursBankView", "GET"): ("main", 200, None, None),
    ("apps.bookings.views_organization_hours_org.OrganizationOwnHoursLedgerView", "GET"): (
        "main", 200, None, lambda w: _hours_link(w)),
    (MOD + "views_self_service.OrganizationSelfServiceView", "GET"): ("main", 200, None, None),
    (MOD + "views_self_service.OrganizationSelfServiceView", "POST"): (
        "main", 201, lambda w: {"name": "D07 Self", "slug": "d07-self-org"}, None),
    # Round 14 lane C (`adapters/d07_org_builders_r14c`): email sender and hosting invitations.
    **R14C_BUILDERS,
    ("apps.events.programme.views_insights.OrganizationEventInsightsView", "GET"): ("main", 200, None, None),
    ("apps.operations.views_org_reports.OrganizationAnalyticsView", "GET"): (
        "main", 200, None, lambda w: {"organization_id": w.orgs["main"].pk, "report_key": "taken-items"}),
}


def _hours_link(world):
    """The ledger route needs the organization linked to the home space (a link row, as the staff allowance route requires)."""
    from apps.organizations.models import OrganizationMakerspace
    from django.db import transaction
    from apps.bookings.models_organization_hours import OrganizationHoursAllowance
    from apps.core.lock_order import lock_makerspaces
    with transaction.atomic():
        lock_makerspaces((world.home.pk,), role="write")
        OrganizationMakerspace.objects.get_or_create(organization=world.orgs["main"], makerspace=world.home)
        # An organization with no bank at the space reads as not found, so the admitted actors need one.
        OrganizationHoursAllowance.objects.get_or_create(organization=world.orgs["main"], makerspace=world.home,
                                                         defaults={"allowance_minutes": 60})
    return {"makerspace_id": world.home.pk}


@pytest.fixture(scope="module")
def org_world(django_db_setup, django_db_blocker):
    from types import SimpleNamespace
    from django.utils import timezone
    from apps.accounts.models import User
    from apps.organizations import services_invitations
    from apps.organizations.models import Organization, OrganizationMembership
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
    from tests.organizations.test_org_authority import make_user
    from tests.stage4.helpers import bearer_client

    with django_db_blocker.unblock(), seed_context():
        home = live_space("d07-org-home", MODULE_KEYS)
        actors = {kind.SUPER: make_user("d07-org-super", is_superuser=True, role=User.Role.SUPERADMIN)}
        for name in (kind.GOV_ALL, kind.GOV_PROFILE, kind.GOV_MEMBERS, kind.MEMBER, kind.OUTSIDER, kind.OTHER_GOV):
            actors[name] = make_user("d07-org-" + name.replace("_", "-"))
        for actor in actors.values():
            actor.access_status = User.AccessStatus.ACTIVE
            actor.email_verified_at = timezone.now()
            actor.must_change_password = False
            actor.save(update_fields=["access_status", "email_verified_at", "must_change_password"])
        states = {"main": "approved", "pending": "pending_review", "changes": "changes_requested"}
        orgs = {key: Organization.objects.create(name="D07 " + key, slug="d07-org-" + key, review_status=status)
                for key, status in states.items()}
        memberships = {}
        for org in orgs.values():
            for name in (kind.GOV_ALL, kind.GOV_PROFILE, kind.GOV_MEMBERS, kind.MEMBER):
                memberships[(org.slug, name)] = OrganizationMembership.objects.create(
                    organization=org, user=actors[name], governance_actions=sorted(kind.HELD[name]),
                    granted_actions=["view_audit"] if name == kind.GRANTED else [])
        elsewhere = Organization.objects.create(name="D07 elsewhere", slug="d07-org-elsewhere")
        OrganizationMembership.objects.create(organization=elsewhere, user=actors[kind.OTHER_GOV],
                                              governance_actions=sorted(kind.BOTH))
        invitation, _token = services_invitations.create_invitation(
            orgs["main"], actor=actors[kind.GOV_ALL], governance_actions=[], granted_actions=[], expires_in_days=7)
        # An organization governor reaches the delegable organization routes (FIX-EVENTS-2) through the same MFA
        # standing the surface gate asks of every delegated staff session, so their harness session is stamped.
        governors = {kind.GOV_ALL, kind.GOV_PROFILE, kind.GOV_MEMBERS, kind.OTHER_GOV}
        browser = {name: bearer_client(actor, recent=True, mfa=name in governors) for name, actor in actors.items()}
        native = {name: clients_for(actor, home)["native"] for name, actor in actors.items() if name != kind.SUPER}
        yield SimpleNamespace(home=home, actors=actors, orgs=orgs, invitation=invitation, browser=browser, native=native,
                              plain_membership=memberships[(orgs["main"].slug, kind.MEMBER)])
        transaction.set_rollback(True)


def org_case(op):
    return pytest.param(op, id=op.method + ":" + op.path)


@pytest.mark.parametrize("op", [org_case(op) for op in operations() if staff(op) and kind.is_org_derived(op)])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_every_organization_actor_gets_the_outcome_membership_authority_decides(op, transport, org_world, settings, monkeypatch):
    from tests.census.assertions_census_D07 import rollback_block
    from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes

    settings.ORGANIZATION_SELF_CREATION_ENABLED = True
    from tests.census.adapters.d07_org_builders_r14c import enable_hosting
    enable_hosting(settings, monkeypatch)  # round 14 lane C
    key = (op.cls.__module__ + "." + op.cls.__qualname__, op.method)
    state, success, body, bindings = BUILDERS[key]
    req = kind.contract_for(op)
    world, mismatches = org_world, {}
    path = {"pk": world.orgs[state].pk, **(bindings(world) if bindings else {})}
    payload = body(world) if body else None
    for actor in kind.ACTORS:
        expected = kind.verdict(req, actor, transport)
        if expected is None:
            continue
        client = (world.browser if transport == "browser" else world.native)[actor]
        if expected == "admitted":
            with rollback_block():
                response = send(client, op, body=payload, bindings=path, tenant=world.home.pk)
                transaction.set_rollback(True)
            got = (response.status_code, None) if response.status_code == success else answer(response)
            want = (success, None)
        else:
            before = domain_audit_count()
            with no_domain_writes(route_name=op.bare_name):
                response = send(client, op, body=payload, bindings=path, tenant=world.home.pk)
            assert domain_audit_count() == before, "a refused organization actor wrote an audit row"
            got, want = answer(response), expected
        if got != want:
            mismatches[actor] = (want, got, getattr(response, "data", None))
    assert mismatches == {}, (op.key, transport, mismatches)


def test_every_organization_contract_is_live_and_has_a_request_builder():
    live = {(op.cls.__module__ + "." + op.cls.__qualname__, op.method) for op in operations() if op.cls is not None}
    assert set(kind.CONTRACTS) <= live, "Stale organization contract"
    assert set(BUILDERS) == set(kind.CONTRACTS), "Every organization contract needs exactly one request builder"

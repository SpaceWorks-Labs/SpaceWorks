"""Organization public-page editor mounts for the D07 role census (round 14 lane E; decision 1066).

The page editor classes (`makerspaces/public_page_editor_views.py`, `public_page_asset_views.py`) are one view mounted twice
(`public_page_editor_urls.patterns`): `makerspace-public-page-*` (a ROUTE row in `role_contracts_r13_02`, decided by the local
Space Manager role) and `organization-public-page-*`, which this module covers. The organization mount is NOT decided by a tenant
role, so it cannot be a role-matrix row (and `test_kinds_r13_census_D07` pins that no organization mount sits in `ROUTE_POLICY`).
It is decided by `OrganizationMembership` governance, exactly like the `apps.organizations.*` routes of `d07_org_kind`, and is
run for the same seven organization actors (`test_org_page_matrix_census_D07.py`).

The gate, read from `public_page_authority` (`read_organization_governor` / `lock_organization_governor`):
1. surface: the `IsActiveStaff` standing gate. `surface_policy._delegated` admits a governance seat on its own ONLY for url names
   starting `admin-organization` (or `organization-analytics`); `organization-public-page-*` does not, so an account whose only
   standing is a governance seat is refused 403 here ("A staff role in this makerspace is required.") although the view's own
   gate would admit it. PRODUCT DEFECT (reported, one red test): `surface_policy.py:103-108`. The account that reaches the
   view is a governor who ALSO holds a staff role. On a NATIVE session every actor is refused (delegated authority);
2. `reject_platform(actor)`: the platform superadmin is refused 403 ("Organization pages are deployment-global and stay
   owner-only"; this differs from the generic organization rows, where the superadmin is admitted);
3. the organization row (`get_object_or_404`), then the ACTIVE membership's governance actions must hold
   `manage_organization_profile` (403 otherwise, also for a governor of ANOTHER organization, who holds no seat here).
Admitted: a governor with `manage_organization_profile` who also holds a staff role (`STAFF_GOV`); the pure governors are the
defect's subject (`PURE_GOVERNORS`, `test_a_pure_organization_governor_reaches_the_page_editor`).
"""
from apps.accounts.claim_routes_public_pages import ORGANIZATION_PAGE_EDITORS
from tests.census.adapters import d07_org_kind as org

STAFF_GOV, STAFF_MEMBERS_GOV, STAFF_ONLY = "staff_profile_governor", "staff_members_governor", "staff_without_seat"
PURE_GOVERNORS = frozenset({org.GOV_ALL, org.GOV_PROFILE})  # a governance seat and no staff role: the reported defect
ACTORS = (*org.ACTORS, STAFF_GOV, STAFF_MEMBERS_GOV, STAFF_ONLY)
STAFF_ACTORS = frozenset({STAFF_GOV, STAFF_MEMBERS_GOV, STAFF_ONLY})
SEATS = {STAFF_GOV: ["manage_organization_profile"], STAFF_MEMBERS_GOV: ["manage_organization_members"]}


def is_org_page(op):
    return op.bare_name in ORGANIZATION_PAGE_EDITORS


def verdict(actor, transport):
    """`admitted`, a refusal `(status, code)`, or None when the actor is outside the row's domain (not asserted)."""
    if transport == "native":
        return None if actor == org.SUPER else org.REFUSED  # no native superadmin session exists (device-context trigger)
    if actor in PURE_GOVERNORS:
        return None  # the defect's subject: asserted by its own test, not by the green matrix
    return "admitted" if actor == STAFF_GOV else org.REFUSED

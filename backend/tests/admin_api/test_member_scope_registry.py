"""backend-B15 (decision 2188): a new staff handler that names a member takes a scope step or a reasoned exemption.

`member_scope_walk` reads the handlers; `member_scope_exempt` holds the reasons. No database is used.
"""
import pytest

from tests.admin_api import member_scope_samples as samples
from tests.admin_api import member_scope_walk as walk
from tests.admin_api.member_scope_exempt import EXEMPT

FIXED = (
    "admin_api.views_community_minors.MinorProfileListView.get",
    "admin_api.views_community_minors.MinorClearView.post",
    "admin_api.views_community_minors.MinorConsentRecordView.get",
    "admin_api.views_community_minors.GuardianConsentRevokeView.post",
    "admin_api.views_membership_erasure_import.ImportedMemberListView.get",
    "admin_api.views_guest_passes.GuestPassListView.get",
    "admin_api.views_guest_passes.GuestPassRevokeView.post",
    "admin_api.views_guest_passes.GuestPassDeskSaleView.post",
    "admin_api.views_invitation_requests.InvitationRequestListView.get",
    "admin_api.views_machine_service_files.MachineServiceFileUrlView.get",
    "admin_api.views_machine_service_files.MachineServiceFileDeleteView.delete",
    "admin_api.views_machine_access.MachineAccessView.get",
    "admin_api.views_machine_access.MachineAccessRevokeView.post",
    "admin_api.views_memberships.MembershipRoleAssignView.patch",
)


@pytest.fixture(scope="module")
def unscoped():
    return set(walk.unscoped_member_handlers())


def test_every_unscoped_member_handler_has_a_reason(unscoped):
    listed = {key for keys in EXEMPT.values() for key in keys}
    missing = sorted(unscoped - listed)
    assert not missing, (
        "These staff handlers name a member and reach no unit-scope step. Narrow them with "
        f"apps.makerspaces.member_unit_scope, or add them to member_scope_exempt with a reason: {missing}")


def test_the_fixed_handlers_keep_their_scope_step(unscoped):
    listed = {key for keys in EXEMPT.values() for key in keys}
    assert not sorted(set(FIXED) & (unscoped | listed))
    reached = {key for view in set(walk._views(walk.get_resolver())) for key, _, _ in walk._handlers(view)}
    assert not sorted(set(FIXED) - reached), "a renamed handler left this list behind"


@pytest.mark.parametrize("name,expected", [
    ("InheritedHandler", "InheritedHandler.post"),
    ("HookBesideOwnHandler", "HookBesideOwnHandler.post"),
    ("OtherWords", "OtherWords.post"),
    ("function_view", "function_view"),
])
def test_the_walk_sees_a_member_however_the_view_is_written(name, expected):
    view = getattr(samples, name)
    view = getattr(view, "cls", view)
    assert f"tests.admin_api.member_scope_samples.{expected}" in walk.unscoped_handlers_of(view)


def test_the_walk_accepts_a_narrowed_sample_and_reaches_staff_routes_outside_admin():
    assert walk.unscoped_handlers_of(samples.Narrowed) == []
    seen = {view.__module__ for view in walk._views(walk.get_resolver())}
    assert any(module.startswith("apps.integrations.") for module in seen)

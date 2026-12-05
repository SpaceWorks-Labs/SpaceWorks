"""D07-R11 (593(1)/(2)): the legacy staff listing refuses standing staff who cannot manage the space.

`StaffListCreateView.get_queryset` answered a 200 empty list to any active staff member who held neither
`manage_staff` (superadmin only) nor `manage_makerspace`. Authority is still scope-filtered (nobody ever saw a row
they could not manage), but a staff member without the action must be told 403 `permission_denied`, not handed an
empty page that reads as "no staff here". Scope stays tenant-bound: a Space Manager lists only their own space.
"""
import pytest

from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import authenticated_client, make_space

pytestmark = pytest.mark.django_db

LIST = "/api/v1/admin/users/{role}"


def _list(user, role):
    return authenticated_client(user).get(LIST.format(role=role))


@pytest.mark.parametrize("slug", ["booking_manager", "event_manager", "machine_manager", "inventory_manager", "handover"])
def test_staff_without_manage_makerspace_is_refused_on_every_delegable_listing(slug):
    space = make_space(f"d07r11-staff-{slug}")
    actor = staff_account(space, f"d07r11-{slug}", slug)
    for role in ("booking-managers", "event-managers", "machine-managers", "inventory-managers", "handover"):
        response = _list(actor, role)
        assert response.status_code == 403, (slug, role, response.content)


def test_space_manager_lists_only_their_own_space_and_other_spaces_stay_hidden():
    mine, other = make_space("d07r11-staff-mine"), make_space("d07r11-staff-other")
    manager = staff_account(mine, "d07r11-sm", "space_manager")
    own = staff_account(mine, "d07r11-own-booker", "booking_manager")
    foreign = staff_account(other, "d07r11-foreign-booker", "booking_manager")
    response = _list(manager, "booking-managers")
    assert response.status_code == 200
    rows = response.json()["results"]
    names = {row["user"]["username"] for row in rows}
    assert own.username in names and foreign.username not in names


def test_the_pre_fix_queryset_answered_200_empty_so_the_403_is_the_new_guard(monkeypatch):
    """Characterises the bug: with the old get_queryset (no refusal) the same actor gets a 200 empty page."""
    from apps.accounts import rbac
    from apps.admin_api import views_users
    from apps.makerspaces.models import MakerspaceMembership

    def old(self):
        queryset = MakerspaceMembership.staff_tracks.select_related("user", "makerspace").filter(
            role=self.kwargs["role"])
        scope = rbac.makerspaces_for_action(self.request.user, rbac.Action.MANAGE_STAFF)
        if scope is rbac.ALL:
            return queryset
        manage = rbac.makerspaces_for_action(self.request.user, rbac.Action.MANAGE_MAKERSPACE)
        return queryset.filter(makerspace_id__in=manage) if manage is not rbac.ALL else queryset

    space = make_space("d07r11-staff-before")
    actor = staff_account(space, "d07r11-before", "booking_manager")
    assert _list(actor, "booking-managers").status_code == 403
    monkeypatch.setattr(views_users.StaffListCreateView, "get_queryset", old)
    before = _list(actor, "booking-managers")
    assert before.status_code == 200 and before.json()["results"] == []

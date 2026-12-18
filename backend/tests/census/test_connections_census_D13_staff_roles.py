"""Staff role and printer-queue reads follow their own module switches."""
import pytest
from django.urls import reverse
from tests.census.inventory_census_D07 import answer
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import world
from tests.fixed_roles.helpers import staff_account
from tests.modules.switch_matrix_object_helpers import client_for

from apps.machines.models import MachineType, ServiceQueue
from apps.makerspaces.models import MakerspaceMembership

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_auth]
GRANTABLE = (
    ("inventory_manager", "Inventory Manager"), ("machine_manager", "Machine Manager"),
    ("event_manager", "Event Manager"), ("booking_manager", "Booking Manager"),
    ("handover", "Handover"), ("technician", "Technician"), ("shop_manager", "Shop Manager"),
    ("fundraising", "Fundraising"),
)


@pytest.mark.parametrize("module,removed", [
    ("bookings", {"booking_manager"}),
    ("events", {"event_manager"}),
    ("machines", {"machine_manager", "technician"}),
    ("shop", {"shop_manager"}),
])
def test_staff_role_policy_hides_only_grants_for_the_disabled_module(module, removed):
    space = world("d13-staff-roles", {"bookings", "events", "machines", "shop"})
    viewer = staff_account(space, "d13-roles-viewer", "space_manager")
    assignees = [staff_account(space, f"d13-holder-{role}", role) for role in sorted(removed)]
    client = client_for(viewer, space, native=False)
    path = reverse("admin-staff-roles", args=[space.pk])
    tracks = MakerspaceMembership.staff_tracks.filter(makerspace=space)
    full_catalogue = [{"slug": slug, "name": name, "combinable": True} for slug, name in GRANTABLE]
    expected_off = [role for role in full_catalogue if role["slug"] not in removed]

    def read():
        response = client.get(path)
        assert answer(response) == (200, None), response.data
        assert response["Cache-Control"] == "private, no-store"
        assert response.data["count"] == len(assignees) + 1
        assert response.data["policy"]["can_manage_space_managers"] is False
        return response.data["policy"]["grantable_roles"]

    reader_cycle(
        space, module, read, expected_on=full_catalogue, expected_off=expected_off,
        readers={("apps/admin_api/views_staff_roles.py", "policy")}, retained=(tracks,),
    )


@pytest.mark.area_machines
def test_local_staff_queue_refusal_respects_machine_service_before_action_denial():
    space = world("d13-printer-queue", {"machine_service"})
    manager = staff_account(space, "d13-printer-queue-manager", "space_manager")
    handover = staff_account(space, "d13-printer-queue-handover", "handover")
    printer = MachineType.objects.get(makerspace__isnull=True, slug="3d_printer")
    queue = ServiceQueue.objects.create(makerspace=space, machine_type=printer, name="Public Requests")
    route = reverse("admin-machine-service-public-printer-queue", args=[space.pk])
    allowed = client_for(manager, space, native=False)
    refused = client_for(handover, space, native=False)

    def read():
        manager_result = allowed.get(route)
        desk_result = refused.get(route)
        return [(answer(response), response.data.get("module")) for response in (manager_result, desk_result)], (
            manager_result.data if manager_result.status_code == 200 else None)

    off = ((404, "module_disabled"), "machine_service")
    reader_cycle(
        space, "machine_service", read,
        expected_on=([((200, None), None), ((403, "permission_denied"), None)], {"id": queue.pk, "enabled": True}),
        expected_off=([off, off], None), readers={("apps/admin_api/views_machine_public_queue.py", "_space")},
        retained=(ServiceQueue.objects.filter(makerspace=space),),
    )

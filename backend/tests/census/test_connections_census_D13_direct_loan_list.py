"""The lending switch limits direct-loan reads while keeping returns available."""
import pytest
from django.urls import reverse

from apps.hardware_requests.models import HardwareRequest, PublicToolLoan
from tests.census.creator_observations_census_D01 import snapshot
from tests.census.inventory_census_D07 import answer, clients_for
from tests.census.links_census_D13 import gate_sites
from tests.census.read_sites_census_D13 import observed
from tests.census.switches_census_D13 import set_feature, world
from tests.fixed_roles.helpers import staff_account
from tests.rbac_f6_helpers import community_member

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_lending]
KEY = "inventory.self_checkout"
READER = ("apps/hardware_requests/permissions.py", "scope_direct_loan_list")


def test_direct_loan_list_keeps_only_open_returns_while_lending_is_off():
    space = world("d13-direct-queue", {"bookings", "membership"}, features={KEY})
    empty = world("d13-direct-queue-empty", set(), features={KEY})
    borrower = community_member(space, "direct-queue-borrower").user
    limited = staff_account(space, "d13-direct-queue-booker", "booking_manager")
    limited_client = clients_for(limited, space)["browser"]
    route = "hardware_requests:direct-loans"
    url = reverse(route, args=[space.pk])
    empty_url = reverse(route, args=[empty.pk])

    def handout(state, status):
        row = HardwareRequest.objects.create(
            makerspace=space, requester=borrower, requester_username=borrower.username, status=state,
        )
        return PublicToolLoan.objects.create(
            makerspace=space, requester=borrower, request=row, target_type="direct",
            target_id=row.pk, target_label="Retained handout", source="admin_direct", status=status,
        )

    closed = handout("returned", "returned")
    active = handout("issued", "checked_out")
    retained = (PublicToolLoan.objects.filter(makerspace=space), HardwareRequest.objects.filter(makerspace=space))
    before = snapshot(retained)
    upstream = "feature:" + KEY
    required = {(path, line, upstream) for (_, key), sites in gate_sites().items() if key == upstream
                for path, function, line in sites if (path, function) == READER}
    assert len(required) == 3
    across_states = set()

    for phase in ("on", "off", "restored"):
        enabled = phase != "off"
        if phase != "on":
            set_feature(space, KEY, on=enabled)
            set_feature(empty, KEY, on=enabled)

        def call():
            return (space._d13_settings_client.get(url), empty._d13_settings_client.get(empty_url),
                    limited_client.get(url))

        (queue, empty_queue, denied), trace = observed(call)
        assert answer(queue) == (200, None)
        expected = [active.pk, closed.pk] if enabled else [active.pk]
        assert queue.data["count"] == len(expected)
        assert {item["id"] for item in queue.data["results"]} == set(expected)
        if enabled:
            assert answer(empty_queue) == (200, None)
            assert empty_queue.data["count"] == 0 and empty_queue.data["results"] == []
            assert answer(denied) == (403, "permission_denied")
        else:
            for response in (empty_queue, denied):
                assert (*answer(response), response.data["feature"]) == (404, "feature_disabled", KEY)
        accessed = required & trace.switches
        assert len(accessed) == (2 if enabled else 3), (phase, accessed)
        across_states.update(accessed)
        assert snapshot(retained) == before
    assert across_states == required

"""D07-INV lane B: scalar request-id reads and writable relations of lane-B apps (obligations 2, 3 and 4).

* `procurement ToBuyItemSerializer.machine_type` (POST to-buy-list): foreign and missing id of ONE body field of a valid local
  command; decided answer = the canonical 404 `not_found`, identical for both. DRF's field-keyed 400 `does_not_exist` is the
  established strict xfail `RelatedConcealmentDefect` (CENSUS-D07-2).
* `devices AdapterCredentialListView.get` `?user_id=`: a FILTER inside the caller's tenant. A foreign user (who holds a real
  credential in the other tenant) and a missing user answer the SAME 200 empty list: nothing of another tenant is read.
"""
import pytest

from tests.census.assertions_census_D07 import canonical_related_refusal
from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
from tests.census.inv_probe_D07 import id_probe, worlds
from tests.census.inventory_census_D07 import MISSING, answer, operations, send
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_lane_b, pytest.mark.inv_procurement,
              pytest.mark.inv_devices]


def operation(name, method):
    return next(op for op in operations() if op.bare_name == name and op.method == method)


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_to_buy_machine_type_conceals_foreign_and_missing_value(transport, object_world):
    from apps.machines.models import MachineType
    op = operation("to-buy-list", "POST")
    responses, _prepared = id_probe(op, "machine_type", MachineType, transport, object_world)
    for response in responses:
        with canonical_related_refusal(response, "machine_type"):
            assert answer(response) == (404, "not_found"), (op.key, transport, response.data)
    assert responses[0].data == responses[1].data


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_adapter_credential_list_user_filter_reads_nothing_of_another_tenant(transport, object_world):
    from apps.devices import services_adapter_credentials as creds
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_factory import prepare

    op = operation("devices:admin-adapter-credentials", "GET") if any(
        o.bare_name == "devices:admin-adapter-credentials" for o in operations()) else operation("admin-adapter-credentials", "GET")
    home, away = worlds(object_world)
    from tests.events.checkin_helpers import make_member
    holders = {}
    for world, secret in ((home, "d07-b-home-nfc-secret"), (away, "d07-b-away-nfc-secret")):
        holders[world.space.pk] = make_member(world.space, "d07b-cred")  # an ACTIVE community member (the writer refuses staff-track rows)
        with boundary_tenant_write(world.space.pk):
            creds.set_credential(world.actor, world.space.pk, holders[world.space.pk].pk, "nfc", secret)
    away_owner = holders[away.space.pk]
    client = object_world.clients[transport]
    prepared = prepare(op, home, transport=transport)
    own = send(client, op, query={"user_id": holders[home.space.pk].pk}, bindings=prepared.bindings)
    assert own.status_code == 200 and len(own.data) == 1, (own.status_code, own.data)
    before = domain_audit_count()
    responses = []
    for target in (away_owner.pk, MISSING):
        with no_domain_writes(route_name=op.bare_name):
            responses.append(send(client, op, query={"user_id": target}, bindings=prepared.bindings))
    assert domain_audit_count() == before
    assert [answer(r) for r in responses] == [(200, None), (200, None)], [(answer(r), r.data) for r in responses]
    assert list(responses[0].data) == [] and list(responses[1].data) == []

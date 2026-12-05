"""D07 inventory lane A: foreign-object slots whose HOME target is a builder-made row, not the actor's own (obligation 1).

The shared slot probe asserts the bound slot equals `local_row(model, home)`: the actor's OWN row. Staff-role, member-role,
machine-scope and unit routes act on ANOTHER person's membership (self-targeting is refused), so their local target is the row
the lane builder made (`inv_lane_a_01_D07`). Same probe otherwise: the unmodified HOME request is admitted, then the slot is
replaced by the real row of the OTHER tenant (made by the same builder in the away world) and by a missing id; no domain
write, no seeded row changed, and both answers are the SAME typed refusal (staff decided oracle: `foreign_answer` for the tenant
slot, 404 `not_found` for a child slot). Retired routes (`certifications_retired`, 410 for every caller) answer 410 for all three.
"""
import pytest

from tests.census.adapters.d07_factory import prepare
from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
from tests.census.inv_lane_a_03_D07 import RETIRED, explicit_slots, ident, pinned, EXPLICIT
from tests.census.inv_open_sets_D07 import app_of
from tests.census.inv_pins_D07 import qualifying
from tests.census.inv_probe_D07 import admitted, early, platform_only, refusal_pair, worlds
from tests.census.inventory_census_D07 import MISSING, answer, send
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_lane_a_explicit]
RETIRED_ANSWER = (410, "certifications_retired")
# `StaffRoleSerializer.pii_masked` is `required=False` and `accounts/pii_presentation.py:138` emits it ONLY when masking applies, so the
# declared-fields witness of the shared control is wrong for an unmasked Space Manager. The control here is the declared success status
# plus the row's own `id` and `status` (always present).
STATUS_WITNESS = frozenset({"admin-staff-roles-detail", "admin-staff-roles-restore", "admin-staff-roles-revoke"})


# The declared response serializers of these two routes have NO required field (every setting is optional), so the shared control cannot
# derive a witness (D07_UNCLASSIFIED_SUCCESS). The reviewed witness is the settings fields the route always serialises
# (`views_machine_job_board.JobSettingsSerializer`, `views_machine_type_policy.MachineTypePolicySerializer`), with the declared 200.
CONTRACTS = {"admin-machine-type-job-settings": ("accepts_job_requests", "max_open_jobs", "quote_mode"),
             "admin-machine-type-policy": ("cert_reminder_days", "reminder_lead_days", "grace_days")}


def contract_admitted(op, client, prepared):
    from django.db import transaction
    from tests.census.assertions_census_D07 import require_success, rollback_block
    with rollback_block():
        response = send(client, op, body=prepared.body, bindings=prepared.bindings, query=prepared.query)
        transaction.set_rollback(True)
    require_success(op, response, (200, None, CONTRACTS[op.bare_name]))


def status_admitted(op, client, prepared):
    from django.db import transaction
    from tests.census.assertions_census_D07 import rollback_block, success_contract
    expected = success_contract(op)[0]
    with rollback_block():
        response = send(client, op, body=prepared.body, bindings=prepared.bindings, query=prepared.query)
        transaction.set_rollback(True)
    data = getattr(response, "data", None)
    assert response.status_code == expected and isinstance(data, dict) and {"id", "status"} <= set(data), (op.key, response.status_code, data)


def cases():
    keep = None if qualifying(lane="a") else pinned(EXPLICIT)
    return [pytest.param(*item, id=ident(item), marks=getattr(pytest.mark, "inv_" + app_of(item[0])))
            for item in explicit_slots() if keep is None or ident(item) in keep]


@pytest.mark.parametrize("op,converter,selector,model,kind", cases())
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_builder_made_target_has_real_foreign_and_missing_probes(op, converter, selector, model, kind, transport, object_world):
    from tests.census.oracles_census_D07 import foreign_answer

    home, away = worlds(object_world)
    client = object_world.clients[transport]
    prepared = prepare(op, home, transport=transport)
    foreign = prepare(op, away, transport=transport).bindings[selector]
    local = prepared.bindings[selector]
    assert foreign != local and type(foreign) is type(local), (op.key, selector, local, foreign)
    retired = op.bare_name in RETIRED
    if retired:
        assert answer(send(client, op, body=prepared.body, query=prepared.query, bindings=prepared.bindings)) == RETIRED_ANSWER
    elif op.bare_name in CONTRACTS:
        contract_admitted(op, client, prepared)
    elif op.bare_name in STATUS_WITNESS:
        status_admitted(op, client, prepared)
    elif not platform_only(op) and not early(op):
        admitted(op, client, prepared)

    def retained():
        return ([type(row)._base_manager.filter(pk=row.pk).values().get()
                 for world in (home, away) for row in world.objects.values()], domain_audit_count())

    before, responses = retained(), []
    for target in (foreign, MISSING):
        with no_domain_writes(route_name=op.bare_name):
            responses.append(send(client, op, body=prepared.body, query=prepared.query,
                                  bindings={**prepared.bindings, selector: target}))
        assert retained() == before
    if retired:
        assert [answer(r) for r in responses] == [RETIRED_ANSWER] * 2, [(answer(r), r.data) for r in responses]
        return
    expected = foreign_answer(op, transport) if kind == "tenant" else (404, "not_found")
    for response in responses:
        assert answer(response) == expected, (op.key, selector, transport, response.data)
    from tests.census.assertions_census_D07 import identical_native_refusals
    with identical_native_refusals(responses, transport):
        assert refusal_pair(responses), [(answer(r), r.data) for r in responses]

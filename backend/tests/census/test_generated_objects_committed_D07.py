"""Committed-world twin of test_generated_objects_census_D07 for the routes whose subject needs an outermost transaction.

A website or series image is staged, finalised and attached by a writer that refuses to run inside an open transaction
("Event storage mutations require an outermost transaction boundary"), and the object census's module-long harness block is
exactly that. The role matrix runs these routes in a function-scoped committed world (`test_inv_lane_c_04_D07`); the same
world and the same reviewed subjects are used here, and every probe assertion is the shared one: the HOME request is admitted
(declared result), a foreign id and a missing id answer byte for byte alike, and nothing durable changes. Own module: a
transactional flush may not share a module with the module-scoped rolled-back object world.
"""
from uuid import UUID

import pytest

from tests.census import test_role_matrix_census_D07 as matrix
from tests.census.inv_probe_D07 import worlds
from tests.census.inventory_census_D07 import MISSING, send
from tests.census.test_generated_objects_census_D07 import _admit_home, _probe_foreign_and_missing, generated_cases
from tests.census.test_inv_lane_b_02_D07 import committed_world  # noqa: F401  (fixture)

pytestmark = [pytest.mark.area_tenancy]


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("op,converter,selector,model,primary", [
    pytest.param(*case, id=case[0].method + ":" + case[0].path + ":" + case[2])
    for case in generated_cases() if matrix.needs_committed_matrix(case[0])])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_committed_selector_has_real_foreign_and_missing_probes(
        op, converter, selector, model, primary, transport, committed_world, settings):
    from tests.census.adapters import d07_generated_sweep as sweep
    from tests.census.assertions_census_D07 import require_success, success_contract

    home, away = worlds(committed_world)
    role_world = matrix.build_role_matrix_world(committed_world)
    missing = UUID(int=MISSING) if converter == "uuid" else MISSING
    assert model._base_manager.filter(pk=missing).exists() is False
    # The away space's subject is the foreign row: the matrix's own subject for this route, seeded in the other tenant.
    with sweep.away_identities(), sweep.sweep_world(op, away, transport, role_world, settings) as (foreign_prepared, _storage):
        foreign = model._base_manager.get(pk=foreign_prepared.bindings[selector])
    case = op.bare_name, op.method
    committed_admit = case not in (matrix.batch07.events.ASSETS | matrix.batch11.series.ASSETS
                                   | {matrix.batch20.rows.READ, matrix.batch20.rows.DELETE})
    with sweep.sweep_world(op, home, transport, role_world, settings) as (prepared, storage):
        client = sweep.control_client(op, role_world, transport)
        assert str(prepared.bindings[selector]) != str(foreign.pk), (op.key, selector)
        _probe_foreign_and_missing(op, selector, primary, transport, foreign, missing, [home, away], client, prepared,
                                   getattr(prepared, "query", None))
        if committed_admit:  # an upload is a real committed request (nothing left to probe after it)
            response = send(client, op, body=prepared.body, bindings=prepared.bindings,
                            query=getattr(prepared, "query", None))
            require_success(op, response, success_contract(op))
        else:
            _admit_home(op, client, prepared, storage)

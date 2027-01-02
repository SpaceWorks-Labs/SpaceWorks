"""Hackathon team cancel/leave: an exact keyed retry must replay, not 404 (round 6).

Run d02r6-b found, through the shared factory, that the FIRST team cancel/leave
succeeds (200, team disbanded / membership left, one EventCommandReceipt) while
the identical retry answers 404 not_found: admission_transactions.command runs
owner_standing() (line 99, again at 146 under the lock) BEFORE the receipt lookup
at line 165, and the first command removed exactly that standing. The baseline
and receipt are asserted OUTSIDE the strict marker; only replay/conflict
mismatches may satisfy it (defects_census_D02.ReplayMismatch).
"""
from dataclasses import replace

import pytest

from tests.census.adapters.d02_contracts import receipt_contract, success_status
from tests.census.adapters.d02_dispatch import contract_key, prepare, seeded_world
from tests.census.defects_census_D02 import ReplayMismatch, replay_assertion
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network, seed_context  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.area_api_contract]
CASES = {
    "apps.events.hackathons.views_team_commands.CancelView:POST": "cancel",
    "apps.events.hackathons.views_team_commands.LeaveView:POST": "leave",
}


def _operation(key):
    from tests.census.input_inventory_census_D09 import operations
    found = [op for op in operations() if contract_key(op) == key]
    assert len(found) == 1, (key, found)
    return found[0]


# The world is built per test on committed rows: a world built inside one long transaction keeps its
# source-gate advisory locks (apps/tenant_migration/gate_locks.py) until the module ends, and the census
# dispatch guard (conftest.py) refuses every request made under them.
@pytest.fixture
def team_world():
    with seed_context(transactional=True):
        yield seeded_world()


@pytest.mark.parametrize("key", sorted(CASES))
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_team_cancel_and_leave_retry_replays_the_first_result(key, transport, team_world):
    world = replace(team_world, objects=dict(team_world.objects))
    request = prepare(_operation(key), world, transport)
    contract = receipt_contract(*key.rsplit(":", 1))
    status = success_status(request)
    different = request.changed({"expected_version": request.body["expected_version"] + 1})
    receipts = contract.receipts(request.body["operation_id"])
    assert receipts.count() == 0
    first = request.send()
    assert (first.status_code, first.data.get("code")) == (status, None), first.data
    assert receipts.count() == 1
    before = request.effects()
    with replay_assertion():
        replay = request.send()
        assert (replay.status_code, replay.data) == (status, first.data)
        assert receipts.count() == 1
        unchanged(before)
        refused = different.send()
        assert (refused.status_code, refused.data.get("code")) == (contract.conflict_status, contract.conflict_code)
        assert receipts.count() == 1
        unchanged(before)

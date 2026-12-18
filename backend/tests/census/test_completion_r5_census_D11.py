"""Round-5 lifecycle commands: real success, exact audit/footprint and decided refusals."""
import pytest

from apps.makerspaces.module_registry import core_module_keys
from tests.census.completion_contracts_census_D11 import identity, route_identity
from tests.census.completion_r5_contracts_census_D11 import (
    BY_OWNER, COMMANDS, NAMED_GAPS, credited_identities, mounted,
)
from tests.census.completion_r5_probes_census_D11 import prove
from tests.census.completion_worlds_census_D11 import completion_seed, completion_world, fresh_world  # noqa: F401
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.events.conftest import event_test_host  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_audit, pytest.mark.area_lending,
              pytest.mark.area_reports]
KINDS = {"input", "state", "action", "absent", "tenant"}


def test_every_command_declares_decided_refusals_and_an_exact_audit():
    assert len(BY_OWNER) == len(COMMANDS), "Duplicate command overwrote another"
    for command in COMMANDS:
        assert command.audits and all(isinstance(action, str) and action for action in command.audits)
        assert set(command.refusals) <= KINDS and command.refusals
        assert ("input" in command.refusals) == bool(command.poison)
        assert ("tenant" in command.refusals) <= command.tenant_path
        # A core module has no off state; only a non-core gate may be switched off.
        assert command.gate not in core_module_keys()
    assert all(reason.strip() and "\n" not in reason for reason in NAMED_GAPS.values())
    assert set(NAMED_GAPS).isdisjoint({command.owner for command in COMMANDS})


def test_commands_join_the_live_resolver_including_aliases():
    from tests.census.input_inventory_census_D09 import operations
    from tests.census.route_inventory_census_D11 import routes

    cases = mounted()
    assert {(op.view_key, op.method) for op, _command in cases} == set(BY_OWNER), "A command has no live mount"
    expected = {route_identity(route) for route in routes() if (route.owner, route.method) in BY_OWNER}
    assert credited_identities() == expected
    assert {identity(op) for op in operations() if (op.view_key, op.method) in BY_OWNER} == expected
    # Every named gap is a real, still-mounted controller, so a retired one fails here.
    live_owners = {route.owner for route in routes()}
    assert set(NAMED_GAPS) <= live_owners, sorted(set(NAMED_GAPS) - live_owners)


@pytest.mark.parametrize("transport", ["browser", "native"])
@pytest.mark.parametrize("command", COMMANDS, ids=lambda row: row.owner.rsplit(".", 1)[-1] + ":" + row.method)
def test_each_command_has_gate_success_and_every_decided_refusal(command, transport, completion_world):
    mounts = [op for op, row in mounted() if row == command]
    assert mounts, (command, "Declared command has no live mount")
    for index, operation in enumerate(mounts):
        selected = completion_world if index == 0 else fresh_world(transport)
        prove(operation, command, selected, transport)

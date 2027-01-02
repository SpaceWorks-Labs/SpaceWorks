"""Runtime mount join: construction alone never earns a generated D11 case."""
from collections import Counter

from tests.census.adapters.d09_worlds import DomainWorlds
from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
from tests.census.completion_contracts_census_D11 import identity, route_identity
from tests.census.generated_contracts_census_D11 import compile_plan
from tests.census.generated_preparation_census_D11 import prepare
from tests.census.generated_proofs_census_D11 import preflight, prove
from tests.census.generated_source_census_D11 import SourceGap
from tests.census.input_inventory_census_D09 import operations
from tests.census.generated_inventory_census_D11 import CLIENTS, PROVEN, fact, pending, report


def structural_family(operation):
    if operation.path.startswith("/control/"):
        return "django_control_forms"
    cls = getattr(operation.callback, "cls", None)
    if cls is None:
        return "function_protocols"
    from rest_framework import generics
    if issubclass(cls, generics.GenericAPIView):
        return "generic_model_" + {"POST": "create", "PUT": "update", "PATCH": "update", "DELETE": "destroy"}[
            operation.method]
    return "workflow_commands"


def source_inventory(excluded, *, live=None):
    found, gaps, groups = {}, {}, {}
    candidates = [op for op in operations() if identity(op) not in excluded]
    if live is not None:
        actual = {route_identity(route): route for route in live if route_identity(route) not in excluded}
        standard = {key for key in actual if key[2] in {"POST", "PUT", "PATCH", "DELETE"}}
        assert {identity(op) for op in candidates} == standard, "D09/D11 standard write mount drift"
        for key, route in actual.items():
            if key not in standard:
                groups[key] = "custom_write_verbs"
                gaps[key] = (f"{route.owner}.{route.method.lower()}: exact {route.method} request protocol, "
                             "declared success status, state/effects and silent refusal not supplied by the four-verb factory")
    sizes = Counter(structural_family(op) for op in candidates)
    # Largest unresolved structural families get the constructor budget first.
    # Every candidate is still visited; this ordering grants no exemptions.
    candidates.sort(key=lambda op: (-sizes[structural_family(op)], op.key))
    for operation in candidates:
        key = identity(operation)
        groups[key] = structural_family(operation)
        try:
            plan = compile_plan(operation)
        except (SourceGap, UnsupportedAdapter) as error:
            gaps[key] = operation.key + ": " + fact(error)
        else:
            found[key] = operation, plan
    assert set(found).isdisjoint(gaps)
    assert set(found) | set(gaps) == set(groups)
    return found, gaps, groups


def construct(operation, plan, domains, base, transport):
    from tests.census.adapters.d09_factory import seeded_world
    from tests.census.completion_worlds_census_D11 import warm_browser
    from django.db import connection

    assert connection.get_autocommit() and not connection.in_atomic_block, "D11 construction needs committed isolation (613)"
    selected = domains.for_operation(operation)
    if selected is base:
        selected = seeded_world()  # A committed command cannot poison another case's subject.
    else:
        for key, row in list(selected.objects.items()):
            if type(row)._base_manager.filter(pk=row.pk).exists():
                row.refresh_from_db()
            else:
                del selected.objects[key]
    if transport == "browser":
        warm_browser(selected.clients[transport], selected.actor)
    case = prepare(operation, plan, selected, transport)
    poison = preflight(plan, case, selected)
    assert connection.get_autocommit() and not connection.in_atomic_block
    return selected, case, poison


def execute(live, legacy, completed, world, record_property):
    excluded = {route_identity(route) for route in live if route.key in legacy} | completed
    plans, source_gaps, groups = source_inventory(excluded, live=live)
    outcomes = {key: {client: pending(plan) for client in CLIENTS} for key, (_op, plan) in plans.items()}
    report(record_property, plans, source_gaps, groups, outcomes, phase="before_execution")
    domains = DomainWorlds(world)
    try:
        for key, (operation, plan) in plans.items():
            for transport in CLIENTS:
                try:
                    selected, case, poison = construct(operation, plan, domains, world, transport)
                except (SourceGap, UnsupportedAdapter) as error:
                    outcomes[key][transport] = "construction: " + fact(error)
                    continue
                except Exception as error:
                    outcomes[key][transport] = "construction failed: " + type(error).__name__ + ": " + fact(
                        str(error) or "admitted constructor assertion failed")
                    raise
                outcomes[key][transport] = "behavior started; " + pending(plan)
                try:
                    # Product failures propagate. Only missing constructor/source
                    # facts above are coverage gaps rather than ordinary reds.
                    prove(plan, case, selected, poison)
                except Exception as error:
                    outcomes[key][transport] = type(error).__name__ + ": " + fact(str(error) or "exact behavioral assertion failed")
                    raise
                outcomes[key][transport] = PROVEN
    finally:
        # Full per-family totals and every unexecuted/failed mount survive an
        # early product failure. One transport never earns coverage credit.
        proven, gaps = report(record_property, plans, source_gaps, groups, outcomes, phase="after_execution")
    return proven, gaps

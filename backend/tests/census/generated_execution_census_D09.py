"""Largest-family-first mount join; plans and one-client results earn no credit."""
from functools import lru_cache

import pytest

from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
from tests.census.generated_contracts_census_D09 import compile_plan
from tests.census.generated_http_census_D09 import UnboundedJSONDefect, committed, prove
from tests.census.generated_inventory_census_D09 import CLIENTS, PROVEN, client_join, ordered, report
from tests.census.generated_source_census_D11 import SourceGap


@lru_cache(maxsize=None)
def source_inventory(candidates):
    plans, gaps = {}, {}
    for operation in ordered(candidates):
        try:
            plans[operation.key] = (operation, compile_plan(operation))
        except (SourceGap, UnsupportedAdapter) as error:
            gaps[operation.key] = {"owner": operation.view_key, "missing_fact": str(error)}
        except Exception as error:
            # Retain EVERY later mount and the exact failing discovery fact.
            # The separate assertion below still makes these ordinary failures.
            gaps[operation.key] = {"owner": operation.view_key, "discovery_error": type(error).__name__,
                                   "missing_fact": str(error) or "source discovery assertion failed"}
    assert set(plans).isdisjoint(gaps)
    assert set(plans) | set(gaps) == {op.key for op in candidates}
    return plans, gaps


def execute(candidates, record_property):
    from tests.census.adapters.d09_factory import seeded_world
    from tests.census.adapters.d09_worlds import DomainWorlds

    candidates = tuple(ordered(candidates))
    plans, source_gaps = source_inventory(candidates)
    outcomes = {key: {client: "complete committed hostile corpus not executed" for client in CLIENTS}
                for key in plans}
    proven, gaps = client_join(plans, source_gaps, outcomes)
    report(record_property, "http", candidates, gaps, proven, planned=plans, outcomes=outcomes, phase="before")
    failures = {}
    try:
        for key, (operation, plan) in plans.items():
            for transport in CLIENTS:
                try:
                    committed()
                    # A committed hostile write cannot seed the next mounted
                    # alias's authority or domain subject, nor the other client.
                    world = DomainWorlds(seeded_world()).for_operation(operation)
                    prove(operation, plan, world, transport)
                except (SourceGap, UnsupportedAdapter) as error:
                    outcomes[key][transport] = "construction/read projection: " + str(error)
                except UnboundedJSONDefect as error:
                    outcomes[key][transport] = "CENSUS-D09-1: " + str(error)
                except (Exception, pytest.fail.Exception) as error:
                    detail = f"{type(error).__name__}: {str(error) or 'exact assertion failed'}"
                    outcomes[key][transport] = detail
                    failures[(key, transport)] = detail
                else:
                    outcomes[key][transport] = PROVEN
    finally:
        proven, gaps = client_join(plans, source_gaps, outcomes)
        report(record_property, "http", candidates, gaps, proven, planned=plans, outcomes=outcomes)
    discovery_errors = {key: value for key, value in source_gaps.items() if "discovery_error" in value}
    assert failures == {} and discovery_errors == {}, {
        "generated_http_behavior_failures": failures, "source_discovery_errors": discovery_errors, "named_gaps": gaps}
    return proven, gaps

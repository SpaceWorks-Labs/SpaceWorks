"""Require a race case, passive tracker exercise or reviewed exclusion per API mutation."""

from collections import Counter

import pytest

from tests.flows.node_ids import node_exists
from tests.test_write_admission_route_exercise import route_exercises
from tests.write_admission_census import known
from tests.write_admission_census.builders import reviewed_request
from tests.write_admission_census.catalog import api_mutations, generated_cases
from tests.write_admission_census.exclusions import EXCLUSIONS, REASONS
from tests.write_admission_census.race import STATES, assert_admission


pytestmark = [pytest.mark.area_tenancy, pytest.mark.area_tenant_migration]


def test_race_census_cases_are_resolved(record_property):
    routes = api_mutations()
    generated = generated_cases()
    cases = known.CASES | generated.keys()
    assert cases <= routes.keys(), sorted(cases - routes.keys())
    assert EXCLUSIONS.keys() <= routes.keys(), sorted(EXCLUSIONS.keys() - routes.keys())
    assert not cases & EXCLUSIONS.keys(), sorted(cases & EXCLUSIONS.keys())
    assert not known.CASES & generated.keys(), sorted(known.CASES & generated.keys())
    for key, exclusion in EXCLUSIONS.items():
        assert exclusion.reason in REASONS and exclusion.detail.strip(), (key, exclusion)
        if exclusion.reason == "unauthenticated_public_ingress_tested_elsewhere":
            assert exclusion.test and node_exists(exclusion.test), (key, exclusion.test)

    counts = Counter(exclusion.reason for exclusion in EXCLUSIONS.values())
    record_property("api_mutations", len(routes))
    record_property("race_covered", len(cases))
    for reason in sorted(REASONS):
        record_property(reason, counts[reason])
    remaining = routes.keys() - cases - EXCLUSIONS.keys()
    exercised = route_exercises({key: routes[key] for key in remaining})
    record_property("tracker_exercised", len(exercised))
    uncovered = remaining - exercised.keys()
    missing = "\n".join(f"{method} {routes[key, method]['route']} ({key})" for key, method in sorted(uncovered))
    record_property("uncovered_api_mutations", len(uncovered))
    record_property("uncovered_routes", missing)
    assert not uncovered, (
        f"{len(uncovered)} API route methods need a race builder, tracker exercise or reviewed exclusion:\n{missing}"
    )


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("state,code", STATES)
@pytest.mark.parametrize("key,variant", [
    pytest.param(key, variant, id="-".join((*key, variant) if variant else key))
    for key in sorted(known.CASES & api_mutations().keys())
    for variant in known.EVENT_CASES.get(key, (None,))
])
def test_api_write_admission_race(key, variant, state, code, monkeypatch, settings):
    request = reviewed_request(key, variant, monkeypatch, settings)
    assert_admission(request, state, code, monkeypatch)

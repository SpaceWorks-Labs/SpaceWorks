"""Fail closed when any resolver write lacks an executable audit proof.

Missing fixtures are coverage failures, not product defects, so they are never
xfail-marked or silently exempted. The D11 join is UNFINISHED, so the mounts that still lack a case are PINNED in
open_mounts_census_D11.json: a mount that gains a case, or a new mount without one, fails this guard (a ratchet).
"""
from collections import Counter
import json
from pathlib import Path

import pytest

from tests.census.route_inventory_census_D11 import routes
from tests.census.route_register_census_D11 import registered
from tests.census.completion_contracts_census_D11 import covered_mounts, route_identity
from tests.census.completion_inventory_census_D11 import inventory
from tests.census.completion_worlds_census_D11 import completion_seed, completion_world  # noqa: F401
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.census.generated_execution_census_D11 import execute
from tests.census.named_proofs_census_D11 import named_keys
from tests.events.conftest import event_test_host  # noqa: F401
from tests.census.test_evidence_census_D11 import CASES as EVIDENCE
from tests.census.test_evidence_census_D11 import EXEMPTIONS as EVIDENCE_EXEMPTIONS
from tests.census.test_factory_census_D11 import keys as factory_keys
from tests.census.test_qr_census_D11 import EXPECTED as QR
from tests.census.test_objects_census_D11 import EXPECTED as OBJECTS
from tests.census.test_objects_census_D11 import EXEMPTIONS as OBJECT_EXEMPTIONS
from tests.census.test_seeded_routes_census_D11 import EXEMPTIONS as SEEDED_EXEMPTIONS, WRITES

pytestmark = [pytest.mark.area_audit, pytest.mark.django_db(transaction=True)]
# Every exemption is written in a census module, with an independently reviewable
# explanation. No prefix wildcard, third-party blanket or generated exemption.
EXEMPTIONS = {**EVIDENCE_EXEMPTIONS, **SEEDED_EXEMPTIONS, **OBJECT_EXEMPTIONS}
OPEN_MOUNTS = json.loads(Path(__file__).with_name("open_mounts_census_D11.json").read_text(encoding="utf-8"))


def test_every_resolved_write_has_a_success_and_refusal_case(record_property, completion_world):
    live = routes()
    FACTORY = factory_keys()
    assert live, "The root resolver yielded no unsafe operations"
    ordinary = set(registered())
    cases = set(QR) | set(EVIDENCE) | set(OBJECTS) | set(FACTORY) | {(op.name, op.method) for op in WRITES} | ordinary
    record_property("D11_resolved_write_mounts", len(live))
    completion = covered_mounts()
    # Decision 621: the generated control-plane admin family credits its derived mounts as added
    # contracts; a mount a legacy case already owns keeps that owner (no double ownership).
    from tests.census.control_admin_family_census import credited_identities
    owned = {route_identity(route) for route in live if route.key in cases}
    completion = completion | (credited_identities() - owned - completion)
    # Round 5: reviewed lifecycle commands (accept/reject/assign-box/cancel, problem reports),
    # credited the same way; proven by test_completion_r5_census_D11.py.
    from tests.census.completion_r5_contracts_census_D11 import credited_identities as r5_identities
    completion = completion | (r5_identities() - owned - completion)
    # Hand-written success and refusal tests, registered per route name and method (27 Dec).
    named = named_keys()
    assert named <= {(route.name, route.method) for route in live}, {"retired_named_proofs": sorted(
        named - {(route.name, route.method) for route in live})}
    completion = completion | ({route_identity(route) for route in live
                                if (route.name, route.method) in named and route.key not in cases} - completion)
    record_property("D11_route_exemptions", len(EXEMPTIONS))
    assert len(cases) == len(QR) + len(EVIDENCE) + len(OBJECTS) + len(WRITES) + len(FACTORY) + len(ordinary), "Duplicate case ownership"
    assert len(EXEMPTIONS) == len(EVIDENCE_EXEMPTIONS) + len(SEEDED_EXEMPTIONS) + len(OBJECT_EXEMPTIONS)
    keys = {route.key for route in live}
    assert cases <= keys, {"retired_cases": sorted(cases - keys)}
    assert set(EXEMPTIONS) <= cases
    assert all(isinstance(reason, str) and reason.strip() and "\n" not in reason for reason in EXEMPTIONS.values())
    assert len(live) == len({route.identity for route in live}), "Duplicate mounted operation identities"
    assert completion <= {route_identity(route) for route in live}, {"retired_completion_cases": sorted(
        completion - {route_identity(route) for route in live})}
    # Keep the existing alias and stale-case guards ahead of generated execution.
    counts = Counter(route.key for route in live)
    assert {key: counts[key] for key in cases if counts[key] != 1} == {}
    generated, generated_gaps = execute(live, cases, completion, completion_world, record_property)
    assert generated.isdisjoint(completion)
    assert generated <= {route_identity(route) for route in live}
    record_property("D11_behavioral_contracts", len(cases) + len(completion) + len(generated))
    family_counts, named_gaps = inventory(live, cases, completion, generated=generated, generated_gaps=generated_gaps)
    record_property("D11_completion_family_counts", json.dumps(family_counts, sort_keys=True))
    record_property("D11_named_gaps", json.dumps(named_gaps))
    # One reverse(name) proof must not accidentally vouch for a second mounted
    # alias with the same name but a different URL or callback.
    counts = Counter(route.key for route in live)
    assert {key: counts[key] for key in cases if counts[key] != 1} == {}
    missing = [(route.template, route.name, route.method, route.owner,
                "declared" if route.declared else "function view needs method classification")
               for route in live if route.key not in cases and route_identity(route) not in completion | generated]
    # pytest's repr truncates thousands of mounts (r1: 6,166). Preserve the full
    # machine-readable batch list in JUnit instead of losing it in one assertion.
    record_property("D11_missing_mounts", json.dumps(missing))
    record_property("D11_missing_count", len(missing))
    pinned = {tuple(row) for row in OPEN_MOUNTS["mounts"]}
    now = {tuple(row) for row in missing}
    new, closed = sorted(now - pinned), sorted(pinned - now)
    if new or closed:
        # The exact re-pin payload: copy this line's list into open_mounts_census_D11.json under "mounts".
        print("D11_OPEN_MOUNTS_JSON", json.dumps(missing))
    assert not new and not closed, {"unclassified_new_missing_mounts": new, "pinned_but_now_covered_or_gone": closed,
                                    "missing_count": len(missing), "enumerated": len(live),
                                    "case_contracts": len(cases) + len(completion) + len(generated),
                                    "missing_by_app": dict(Counter(row[3].split(".")[1] for row in missing))}

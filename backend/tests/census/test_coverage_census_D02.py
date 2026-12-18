"""Program-wide D02 coverage guard. Missing fixtures fail, never xfail or skip."""
from collections import Counter

import pytest

from tests.census.registry_census_D02 import (ASPECT_EXEMPTIONS, EXEMPTIONS, PROOFS,
    assertion_lines, declared_cases)
from tests.census.routes_census_D02 import declarations, mounted

pytestmark = [pytest.mark.area_api_contract, pytest.mark.area_webhook, pytest.mark.area_audit]


def test_every_discovered_operation_has_both_required_behavioral_cases(record_property):
    source, live = declarations(), mounted()
    assert source and live, "Discovery must not succeed with an empty operation universe"
    keys = {row.key for row in (*source, *live)}
    cases = declared_cases()
    assert set(cases) == set(PROOFS), {"unregistered_cases": set(cases) - set(PROOFS),
                                       "missing_cases": set(PROOFS) - set(cases)}
    assert set(PROOFS).isdisjoint(EXEMPTIONS)
    assert set(PROOFS) | set(EXEMPTIONS) <= keys, "Retired case/exemption needs review"
    for key, proof in PROOFS.items():
        assert proof.file == cases[key]
        assert assertion_lines(proof, "replay"), (key, "No replay assertions")
        if proof.conflict:
            assert assertion_lines(proof, "conflict"), (key, "No changed-body conflict assertions")
        else:
            assert key + "#changed_body" in ASPECT_EXEMPTIONS, (key, "Missing conflict reason")
    for key, reason in {**EXEMPTIONS, **ASPECT_EXEMPTIONS}.items():
        assert isinstance(reason, str) and reason.strip() and "\n" not in reason, key
        assert key.partition("#")[0] in keys, (key, "Stale exemption")
    from tests.census.adapters.d02_dispatch import contract_key, factory_contracts, uncovered_operations
    factory, gaps = factory_contracts()
    from tests.census.adapters.d02_bodyless import BodylessContract, REASONS
    from tests.census.adapters.d02_preparation import input_contract
    for key, contract in factory.items():
        if isinstance(contract, BodylessContract):
            assert key in REASONS and REASONS[key].strip()
            for operation in uncovered_operations():
                if contract_key(operation) == key:
                    # Drift: a new input field cannot inherit the no-input
                    # aspect reason or silently drop its conflict obligation.
                    kind, _schema, _inspector = input_contract(operation)
                    # An empty closed-object serializer (SavedVaultEmptyInput, EmptyActionSerializer) is still no-input:
                    # input_contract classifies by writable fields, so any new field flips kind to "input" and fails here.
                    assert kind == "bodyless", operation.key
    scheduled = {contract_key(op) for op in uncovered_operations()}
    assert scheduled == {row.key for row in live} - set(PROOFS) - set(EXEMPTIONS)
    assert set(factory).isdisjoint(PROOFS)
    assert set(factory) | set(gaps) == scheduled
    # These witnesses run HTTP, receipt, exact response/code and effect checks;
    # merely scheduling an unsupported factory request is never coverage.
    from tests.census.registry_census_D02 import Proof
    witness = Proof("test_factory_census_D02.py", "test_uncovered_operation_replay_and_changed_intent",
                    "test_uncovered_operation_replay_and_changed_intent", ())
    assert assertion_lines(witness, "replay") and assertion_lines(witness, "conflict")
    missing = sorted(keys - set(PROOFS) - set(factory) - set(EXEMPTIONS))
    record_property("D02_source_mounts", len(source))
    record_property("D02_live_mounts", len(live))
    record_property("D02_contracts", len(keys))
    record_property("D02_behavioral_contracts", len(PROOFS))
    record_property("D02_factory_scheduled_contracts", len(scheduled))
    record_property("D02_factory_code_contracts", len(factory))
    record_property("D02_missing_contracts", len(missing))
    # Preserve every exact remaining key in JUnit even when pytest truncates a
    # long assertion's repr, as it did for Round 7's 19-operation guard failure.
    record_property("D02_missing_contract_keys", missing)
    assert missing == [], {"missing_D02_behavioral_cases": missing, "factory_oracle_gaps": gaps,
                           "by_app": dict(Counter(key.split(".")[1] for key in missing))}


def test_every_mount_of_a_covered_contract_has_an_explicit_transport_case():
    live = mounted()
    counts = Counter((row.key, row.name.rsplit(":", 1)[-1]) for row in live)
    for key, proof in PROOFS.items():
        names = {row.name.rsplit(":", 1)[-1] for row in (*declarations(), *live)
                 if row.key == key and not row.name.startswith("<router-action:")}
        assert names == set(proof.mounts), (key, names, proof.mounts)
        # A new prefix/alias sharing an old URL name cannot inherit its HTTP proof.
        assert {name: count for (contract, name), count in counts.items() if contract == key} == {
            name: 1 for name in names if (key, name) in counts}, key


def test_no_dynamic_template_is_silently_discarded():
    assert [(row.key, row.name) for row in declarations() if row.template == "<dynamic-template>"] == []

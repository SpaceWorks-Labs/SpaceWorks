"""A plan, one client or a failed proof must leave the exact mount as debt."""
import json
from types import SimpleNamespace

import pytest
from django.db import transaction

from tests.census.generated_inventory_census_D11 import CLIENTS, PROVEN, accounting, report
from tests.census.generated_proofs_census_D11 import committed_send

pytestmark = pytest.mark.area_audit
FIRST = ("api/one/<int:pk>/", "one", "DELETE", "apps.example.Destroy")
ALIAS = ("api/alias/<int:pk>/", "alias", "DELETE", "apps.example.Destroy")
PROTOCOL = ("control/command/", "command", "POST", "apps.example.command")


def ledger():
    plans = {FIRST: (None, None), ALIAS: (None, None)}
    gaps = {PROTOCOL: "apps.example.command: admitted CSRF form and exact command effects missing"}
    groups = {FIRST: "generic_model_destroy", ALIAS: "generic_model_destroy", PROTOCOL: "django_control_forms"}
    outcomes = {key: {client: "missing admitted constructor" for client in CLIENTS} for key in plans}
    return plans, gaps, groups, outcomes


def test_source_plans_and_one_transport_cannot_reduce_the_remainder():
    plans, gaps, groups, outcomes = ledger()
    outcomes[FIRST]["browser"] = PROVEN
    proven, remaining, counts = accounting(plans, gaps, groups, outcomes)
    assert proven == set()
    assert set(remaining) == {FIRST, ALIAS, PROTOCOL}
    assert counts == {
        "generic_model_destroy": {"before_missing": 2, "source_plans": 2, "proven": 0, "remaining": 2},
        "django_control_forms": {"before_missing": 1, "source_plans": 0, "proven": 0, "remaining": 1}}


def test_both_clients_credit_only_their_exact_mount_and_keep_the_alias_gap():
    plans, gaps, groups, outcomes = ledger()
    outcomes[FIRST] = {client: PROVEN for client in CLIENTS}
    proven, remaining, counts = accounting(plans, gaps, groups, outcomes)
    assert proven == {FIRST}
    assert set(remaining) == {ALIAS, PROTOCOL}
    assert counts["generic_model_destroy"] == {"before_missing": 2, "source_plans": 2, "proven": 1, "remaining": 1}
    assert remaining[ALIAS] == "browser: missing admitted constructor; native: missing admitted constructor"


def test_failure_diagnostics_preserve_full_partition_family_totals_and_each_client():
    plans, gaps, groups, outcomes = ledger()
    outcomes[FIRST] = {"browser": PROVEN, "native": "AssertionError: exact 204/None and audit not proven"}
    properties = {}
    proven, remaining = report(properties.__setitem__, plans, gaps, groups, outcomes, phase="after_execution")
    assert proven == set() and set(remaining) == {FIRST, ALIAS, PROTOCOL}
    assert json.loads(properties["D11_round3_after_execution_totals"]) == {
        "before_missing": 3, "source_plans": 2, "proven": 0, "remaining": 3}
    named = json.loads(properties["D11_round3_after_execution_named_gaps"])
    assert {tuple(row["mount"]) for row in named} == set(groups)
    assert all(row["missing_fact"].strip() and "\n" not in row["missing_fact"] for row in named)
    assert json.loads(properties["D11_round2_named_gaps"]) == named
    clients = json.loads(properties["D11_round3_after_execution_client_outcomes"])
    assert {tuple(row["mount"]): row["transports"] for row in clients} == outcomes


def test_round4_source_projection_is_separate_from_the_exact_behavioral_remainder():
    plans, gaps, groups, outcomes = ledger()
    outcomes[FIRST]["browser"] = PROVEN
    properties = {}
    proven, remaining = report(properties.__setitem__, plans, gaps, groups, outcomes, phase="after_execution")
    assert proven == set() and set(remaining) == set(groups)
    assert properties["D11_round4_remaining_count"] == 3
    assert json.loads(properties["D11_round4_after_execution_source_projection"]) == {
        "generic_model_destroy": {"before_missing": 2, "source_plans": 2, "proven": 0, "remaining": 2,
                                  "projected_remaining_if_all_source_plans_prove": 0},
        "django_control_forms": {"before_missing": 1, "source_plans": 0, "proven": 0, "remaining": 1,
                                 "projected_remaining_if_all_source_plans_prove": 1}}
    assert properties["D11_round4_after_execution_family_counts"] == properties["D11_round3_after_execution_family_counts"]
    # Same gaps; round 4 serialises with sorted keys, round 3 in insertion order, so compare the decoded documents.
    assert json.loads(properties["D11_round4_after_execution_named_gaps"]) == json.loads(
        properties["D11_round3_after_execution_named_gaps"])


@pytest.mark.parametrize("mutation", ["orphan", "lost_client", "empty_reason", "multiline_reason"])
def test_accounting_fails_closed_for_unbound_or_unnamed_obligations(mutation):
    plans, gaps, groups, outcomes = ledger()
    if mutation == "orphan":
        del groups[ALIAS]
    elif mutation == "lost_client":
        del outcomes[ALIAS]["native"]
    elif mutation == "empty_reason":
        gaps[PROTOCOL] = ""
    else:
        gaps[PROTOCOL] = "first\nsecond"
    with pytest.raises(AssertionError):
        accounting(plans, gaps, groups, outcomes)


@pytest.mark.django_db(transaction=True)
def test_dispatch_refuses_an_outer_atomic_before_the_sender_can_run():
    calls = []
    case = SimpleNamespace(prepared=SimpleNamespace(send=lambda: calls.append("dispatched")))
    with transaction.atomic():
        with pytest.raises(AssertionError, match="committed setup"):
            committed_send(case)
    assert calls == []

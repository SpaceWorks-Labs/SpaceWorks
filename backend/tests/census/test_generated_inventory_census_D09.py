"""Negative controls against plans, aliases or partial clients closing D09."""
import json
from types import SimpleNamespace

import pytest
from django.db import transaction

from tests.census import generated_inventory_census_D09 as inventory
from tests.census.generated_http_census_D09 import committed

pytestmark = pytest.mark.area_api_contract


@pytest.fixture
def mounts(monkeypatch):
    monkeypatch.setattr(inventory, "family", lambda op: op.family)
    return tuple(SimpleNamespace(key=key, family=group) for key, group in (
        ("POST /one [one; Owner]", "scalar"), ("POST /alias [alias; Owner]", "scalar"),
        ("POST /control/x [x; form]", "forms")))


def test_source_plans_one_client_and_an_alias_remain_three_separate_obligations(mounts):
    one, alias, form = (op.key for op in mounts)
    plans = {one: None, alias: None}
    source_gaps = {form: {"missing_fact": "platform MFA, admitted CSRF and form effects missing"}}
    outcomes = {one: {"browser": inventory.PROVEN, "native": "not executed"},
                alias: {client: "not executed" for client in inventory.CLIENTS}}
    proven, gaps = inventory.client_join(plans, source_gaps, outcomes)
    assert proven == set()
    assert set(gaps) == {one, alias, form}
    props = {}
    counts = inventory.report(props.__setitem__, "http", mounts, gaps, proven, planned=plans, outcomes=outcomes)
    assert counts == {"scalar": {"before_missing": 2, "source_plans": 2, "proven": 0, "remaining": 2},
                      "forms": {"before_missing": 1, "source_plans": 0, "proven": 0, "remaining": 1}}
    assert json.loads(props["D09_round2_http_after_totals"]) == {
        "before_missing": 3, "source_plans": 2, "proven": 0, "remaining": 3}
    assert {row["mount"] for row in json.loads(props["D09_round2_http_after_named_gaps"])} == set(gaps)
    outcomes[one]["native"] = inventory.PROVEN
    proven, gaps = inventory.client_join(plans, source_gaps, outcomes)
    assert proven == {one} and set(gaps) == {alias, form}


def test_missing_client_or_mount_cannot_silently_disappear(mounts):
    with pytest.raises(AssertionError):
        inventory.client_join({mounts[0].key: None}, {}, {mounts[0].key: {"browser": inventory.PROVEN}})
    with pytest.raises(AssertionError):
        inventory.accounting(mounts, {}, {mounts[0].key})


def test_constructor_budget_starts_with_the_largest_family_without_dropping_forms(mounts):
    assert [op.key for op in inventory.ordered(reversed(mounts))] == sorted(op.key for op in mounts[:2]) + [mounts[2].key]


@pytest.mark.parametrize("dimension", ["decoder", "http"])
def test_both_guards_emit_compact_lossless_family_counts_to_text_logs(mounts, capsys, dimension):
    props = {}
    gaps = {op.key: "admitted input and its complete corpus remain unexecuted" for op in mounts}
    counts = inventory.report(props.__setitem__, dimension, mounts, gaps, set(), phase="before")
    output = capsys.readouterr().out.splitlines()
    assert json.loads(output[0].removeprefix("D09_COUNTS ")) == {
        "dimension": dimension, "phase": "before", "before_missing": 3,
        "source_plans": 0, "proven": 0, "remaining": 3}
    logged = [json.loads(line.removeprefix("D09_FAMILY ")) for line in output[1:] if line.startswith("D09_FAMILY ")]
    assert len(logged) == 2
    # Round 4: named gaps are also grouped by normalised fact; every mount is counted exactly once.
    facts = [json.loads(line.removeprefix("D09_GAPFACT ")) for line in output if line.startswith("D09_GAPFACT ")]
    assert sum(row["mounts"] for row in facts) == len(gaps) == 3
    assert sum(row["mounts"] for row in json.loads(props[f"D09_round2_{dimension}_before_gap_signatures"])) == 3
    assert {row.pop("family"): row for row in logged} == {
        name: {"dimension": dimension, "phase": "before", **row} for name, row in counts.items()}
    assert json.loads(props[f"D09_round2_{dimension}_before_family_counts"]) == counts
    assert sum(row["remaining"] for row in counts.values()) == len(gaps) == 3


@pytest.mark.django_db(transaction=True)
def test_outer_atomic_is_refused_before_any_http_dispatch():
    committed()
    with transaction.atomic():
        with pytest.raises(AssertionError, match="committed setup"):
            committed()

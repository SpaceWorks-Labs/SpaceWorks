"""Executable time proofs, plus fail-closed census and review completeness guards."""
import re

import pytest
from django.conf import settings

from tests.areas import owners_for_app
from tests.census.adapters.d04_callables import build
from tests.census.defects_census_D04 import PRODUCT_DEFECTS, product_defect_mark
from tests.census.exemptions_census_D04 import DEPENDENCIES
from tests.census.inventory_census_D04 import census, SOURCE_EXCLUSIONS
from tests.census.registry_census_D04 import (
    BEHAVIOR_DEFECTS, BEHAVIOR_EXEMPTIONS, CASES, DERIVED, SWEEP_CASES, TRANSACTIONAL, proof_gaps, reviewed_operations,
    static_defects, static_exemptions, static_gaps,
)
from tests.census.scenarios_census_D04 import SCENARIOS
from tests.census.round2_cases_census_D04 import DATABASE_CASES as ROUND2_DATABASE
from tests.census.round3_cases_census_D04 import DATABASE_CASES as ROUND3_DATABASE
from tests.census.round4_lookup_census_D04 import DATABASE_CASES as ROUND4_DATABASE
from tests.census.round5_lookup_census_D04 import DATABASE_CASES as ROUND5_DATABASE
from tests.census.round6_627_census_D04 import DATABASE_CASES as ROUND6_DATABASE
from tests.census.round8_defects_census_D04 import DATABASE_CASES as ROUND8_DATABASE
from tests.census.round9_trend_census_D04 import DATABASE_CASES as ROUND9_DATABASE
from tests.census.round10_expiry_census_D04 import DATABASE_CASES as ROUND10_DATABASE

DATABASE_CASES = ROUND2_DATABASE | ROUND3_DATABASE | ROUND4_DATABASE | ROUND5_DATABASE | ROUND6_DATABASE | ROUND8_DATABASE | ROUND9_DATABASE | ROUND10_DATABASE
# Decision 759: parallel-lane shards (round11_<lane>_NN_census_D04.py) may export DATABASE_CASES too.
from tests.census.registry_census_D04 import _parallel_groups  # noqa: E402
for _group in _parallel_groups("DATABASE_CASES"):
    DATABASE_CASES = DATABASE_CASES | _group

OPERATIONS, SITES, BEAT, FILES = census()
BY_KEY = {operation.key: operation for operation in OPERATIONS}
GAPS, REVIEWED = proof_gaps(), reviewed_operations()
STATIC_EXEMPTIONS, STATIC_GAPS, STATIC_DEFECTS = static_exemptions(), static_gaps(), static_defects()


def area_marks(path):
    return [getattr(pytest.mark, "area_" + area) for area in owners_for_app(path.split("/")[1])] if path.startswith("apps/") else []


def operation_marks(operation):
    path = (operation.key.removeprefix("beat::").replace(".", "/")
            if operation.key.startswith("beat::") else operation.path)
    return area_marks(path)


def behavior_parameters():
    # Enumerate the source inventory, never just the hand-written cases.
    for operation in OPERATIONS:
        if operation.key not in CASES:
            continue  # A separate per-operation assertion below exposes every gap.
        for scenario in SCENARIOS:
            marks = operation_marks(operation)
            if operation.key in DATABASE_CASES:
                marks.append(pytest.mark.django_db)
            elif operation.key in TRANSACTIONAL or operation.key in SWEEP_CASES:
                marks.append(pytest.mark.django_db(transaction=operation.key in TRANSACTIONAL))
            defect = BEHAVIOR_DEFECTS.get((operation.key, scenario.name))
            if defect:
                marks.append(product_defect_mark(*defect))
            yield pytest.param(operation.key, scenario, id=operation.key + "/" + scenario.name, marks=marks)


@pytest.mark.parametrize("operation,scenario", behavior_parameters())
def test_exact_time_boundary(operation, scenario, monkeypatch):
    build(operation, CASES)(scenario, monkeypatch)


def test_release_rollback_refuses_recorded_activity_even_when_all_watermarks_match(monkeypatch):
    from importlib.util import module_from_spec, spec_from_file_location
    from pathlib import Path
    from unittest.mock import Mock

    script = Path(__file__).resolve().parents[3] / "scripts" / "installer" / "rollback_watermarks.py"
    spec = spec_from_file_location("d04_rollback_watermarks", script)
    rollback = module_from_spec(spec)
    spec.loader.exec_module(rollback)

    backup = "pre-update.sql.gz"
    marks = {"count": 5, "max_id": 5}
    checkpoint = {"schema": 2, "backup": backup, "tables": [{"relation": list(rollback.AUDIT), "marks": marks}]}
    monkeypatch.setattr(rollback, "inventory", lambda cursor: {rollback.AUDIT: {"id": False}})
    table_marks = Mock(return_value=marks)
    monkeypatch.setattr(rollback, "table_marks", table_marks)
    cursor = Mock()
    cursor.fetchone.return_value = (False,)
    cursor.fetchall.return_value = [(*rollback.AUDIT, rollback.ROW_TRIGGER, 29),
                                    (*rollback.AUDIT, rollback.TRUNCATE_TRIGGER, 32)]
    assert rollback.compare(cursor, checkpoint, backup, guarded=True) is None
    table_marks.assert_called_once_with(cursor, rollback.AUDIT, {"id": False})

    cursor.reset_mock()
    table_marks.reset_mock()
    cursor.fetchone.return_value = (True,)
    with pytest.raises(rollback.PostUpdateActivity) as refused:
        rollback.compare(cursor, checkpoint, backup, guarded=True)
    assert type(refused.value) is rollback.PostUpdateActivity
    cursor.execute.assert_called_once_with("SELECT EXISTS (SELECT 1 FROM spaceworks_rollback.activity)")
    table_marks.assert_not_called()


def gap_parameters():
    for operation in OPERATIONS:
        if operation.key in CASES or operation.key in BEHAVIOR_EXEMPTIONS:
            continue
        marks = operation_marks(operation)
        # A pinned gap is a census obligation, never an expected product failure.
        yield pytest.param(operation.key, id=operation.key, marks=marks)


@pytest.mark.parametrize("operation", gap_parameters())
def test_each_time_operation_has_executable_boundary_proof(operation, monkeypatch):
    # Attempt construction through the same factory as the executable census.
    # A missing fixture/oracle raises a named gap; it never counts as proof.
    adapter = build(operation, CASES)
    for scenario in SCENARIOS:
        with monkeypatch.context() as patch:
            adapter(scenario, patch)


def static_parameters():
    for site in SITES:
        marks = area_marks(site.path)
        record = STATIC_DEFECTS.get(site.key)
        if record and record[0] == site.fingerprint:
            marks.append(product_defect_mark(record[1], record[2]))
        yield pytest.param(site, id=site.key, marks=marks)


@pytest.mark.parametrize("site", static_parameters())
def test_clock_is_aware_and_calendar_conversion_is_reviewed(site):
    # Actual naive clocks can never be hidden by an unrelated site exemption.
    assert site.kind != "naive-clock", f"{site.path}:{site.line}: {site.expression}"
    assert site.key in STATIC_EXEMPTIONS, f"{site.path}:{site.line}: {site.expression}"
    fingerprint, reason = STATIC_EXEMPTIONS[site.key]
    assert fingerprint == site.fingerprint, site.key
    assert isinstance(reason, str) and len(reason.strip()) >= 20 and "\n" not in reason, site.key


def test_inventory_has_no_unknown_changed_or_retired_operations(record_property):
    assert len(BY_KEY) == len(OPERATIONS), "Duplicate lexical identities require explicit inventory handling."
    current = {operation.key: operation.fingerprint for operation in OPERATIONS}
    new = sorted(current.keys() - REVIEWED.keys())
    retired = sorted(REVIEWED.keys() - current.keys())
    changed = {key: (REVIEWED[key], current[key]) for key in sorted(REVIEWED.keys() & current.keys())
               if REVIEWED[key] != current[key]}
    missing_proofs = sorted(set(BY_KEY) - set(CASES) - set(BEHAVIOR_EXEMPTIONS))
    record_property("D04_new_operations", [(key, BY_KEY[key].signals, current[key]) for key in new])
    record_property("D04_retired_operations", retired)
    record_property("D04_changed_operations", changed)
    record_property("D04_missing_proofs", missing_proofs)
    assert (new, retired, changed) == ([], [], {}), (
        f"D04 time inventory drift: {len(new)} new, {len(retired)} retired, {len(changed)} changed")
    assert set(CASES) <= set(BY_KEY)
    assert set(GAPS) == set(BY_KEY) - set(CASES) - set(BEHAVIOR_EXEMPTIONS)
    assert not (set(GAPS) & set(BEHAVIOR_EXEMPTIONS))
    for operation, (fingerprint, reason) in BEHAVIOR_EXEMPTIONS.items():
        assert fingerprint == BY_KEY[operation].fingerprint, operation
        assert isinstance(reason, str) and len(reason.strip()) >= 20 and "\n" not in reason, operation
    for operation, (fingerprint, identifier, reason) in GAPS.items():
        assert fingerprint == BY_KEY[operation].fingerprint, operation
        assert re.fullmatch(r"CENSUS-D04-PROOF-\d+", identifier), operation
        assert len(reason.strip()) >= 20 and "\n" not in reason, operation
    for operation, scenario in BEHAVIOR_DEFECTS:
        assert operation in CASES and scenario in {case.name for case in SCENARIOS}


def test_exemption_dependencies_keep_their_reviewed_contract():
    for operation, fingerprint in DEPENDENCIES.items():
        assert BY_KEY[operation].fingerprint == fingerprint, operation


def test_static_review_has_no_unknown_changed_or_unreasoned_exemptions():
    sites = {site.key: site for site in SITES}
    assert len(sites) == len(SITES)
    assert set(sites) == set(STATIC_EXEMPTIONS) | set(STATIC_GAPS) | set(STATIC_DEFECTS)
    assert not (set(STATIC_EXEMPTIONS) & (set(STATIC_GAPS) | set(STATIC_DEFECTS)))
    assert not (set(STATIC_GAPS) & set(STATIC_DEFECTS))
    for records in (STATIC_EXEMPTIONS, STATIC_GAPS, STATIC_DEFECTS):
        for key, record in records.items():
            assert record[0] == sites[key].fingerprint, key
            assert len(record[-1].strip()) >= 20 and "\n" not in record[-1], key
    assert not {site.key for site in SITES if site.kind == "naive-clock"} & set(STATIC_EXEMPTIONS)
    for reason in SOURCE_EXCLUSIONS.values():
        assert isinstance(reason, str) and len(reason.strip()) >= 20 and "\n" not in reason


def test_active_beat_schedule_is_contained_in_unconditional_source_inventory():
    actual = {entry["task"] for entry in settings.CELERY_BEAT_SCHEDULE.values()}
    assert actual <= set(BEAT), sorted(actual - set(BEAT))
    assert all("beat::" + task in BY_KEY for task in BEAT)
    assert {path.split("/")[0] for path in FILES} == {"apps", "config"}


def test_full_dimension_is_discharged():
    # Intentionally NOT xfailed: thousands of unresolved proof gaps must never
    # produce a green certification of the universal CX9 cell.
    assert set(BY_KEY) == set(CASES) | set(BEHAVIOR_EXEMPTIONS), (
        "D04 behavioral census remains incomplete", len(GAPS), sorted(GAPS))
    assert STATIC_GAPS == {}, "Unreviewed calendar conversions remain."


def test_every_xfail_is_a_confirmed_product_defect_with_a_specific_fix():
    active = {record[1] for record in STATIC_DEFECTS.values()}
    active.update(record[0] for record in BEHAVIOR_DEFECTS.values())
    assert active == set(PRODUCT_DEFECTS)
    for site in SITES:
        record = STATIC_DEFECTS.get(site.key)
        if record:
            assert PRODUCT_DEFECTS[record[1]]["location"] == f"{site.path}:{site.line}"
    # Check emitted marks too: restoring a gap/review xfail must fail this audit.
    emitted = []
    for parameters in (behavior_parameters(), gap_parameters(), static_parameters()):
        for parameter in parameters:
            for marker in parameter.marks:
                mark = getattr(marker, "mark", marker)
                if mark.name == "xfail":
                    emitted.append(mark.kwargs["reason"].split(":", 1)[0])
                    assert mark.kwargs["strict"] is True
                    assert mark.kwargs["raises"] is AssertionError
    assert set(emitted) == active

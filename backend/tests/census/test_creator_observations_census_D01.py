"""Regress false quota credit: exception, phase, key, creator and run identity."""
import json

import pytest
from rest_framework.exceptions import ValidationError

from tests.census.build_creator_joins_map_census_D01 import build, join_id, passing_observations, prune_proven_pins
from tests.census.creator_observations_census_D01 import current_test, typed_refusal, explicit_batch

pytestmark = [pytest.mark.area_api_contract, pytest.mark.area_platform]
SITE = "analytics/views_connection.py::ConnectionView.patch"
ROOT = "analytics.views_connection::ConnectionView.patch"
NODE = "tests/census/test_creator_joins_gaps_census_D01.py::test_analytics_connection_creator_zero_last_slot_and_next_are_exact[browser]"


def observation(**overrides):
    return {"run": "run-a", "nodeid": NODE, "site": SITE, "key": "analytics_connections",
            "root": ROOT, "transport": "http", "phase": "refused", "verified": True,
            "when": "call", "no_rows": True, "refusal": [409, "analytics_connections_quota_reached"], **overrides}


def line(marker, row):
    return marker + "\t" + json.dumps(row)


def report(run="run-a", outcome="passed", when="call"):
    return line("CJRESULT2", {"run": run, "nodeid": NODE, "outcome": outcome, "when": when})


def complete_reports(run="run-a"):
    return [report(run=run, when=phase) for phase in ("setup", "call", "teardown")]


@pytest.mark.parametrize("exception", [ValueError("fixture failure"), RuntimeError("quota"),
    ValidationError({"code": "invalid"})])
def test_unrelated_exception_never_becomes_a_quota_refusal(exception):
    assert typed_refusal(exception, "analytics_connections") is None


def test_typed_refusal_is_bound_to_actual_key():
    from apps.managed_hosting.extra_quotas import ExtraQuotaReached
    exc = ExtraQuotaReached("analytics_connections", 0)
    assert typed_refusal(exc, "analytics_connections") == (409, "analytics_connections_quota_reached")
    assert typed_refusal(exc, "devices") is None


@pytest.mark.parametrize("phase", ["setup", "teardown"])
def test_fixture_execution_is_not_a_call_proof(monkeypatch, phase):
    monkeypatch.setenv("PYTEST_CURRENT_TEST", NODE + " (" + phase + ")")
    assert current_test() is None


def test_parameter_identity_is_preserved(monkeypatch):
    monkeypatch.setenv("PYTEST_CURRENT_TEST", NODE + " (call)")
    assert current_test() == NODE


def test_failed_run_cannot_borrow_another_logs_pass():
    failed = [line("CJSPY2", observation()), report(when="setup"), report(outcome="failed"), report(when="teardown")]
    passed = complete_reports(run="run-b")
    data = build([("failed.log", failed), ("passed.log", passed)], {SITE: ("analytics_connections",)}, lambda _: (ROOT,))
    assert all(not row["refused"] for row in data["joins"].values())


def test_different_run_in_the_same_log_cannot_lend_a_pass():
    assert list(passing_observations([line("CJSPY2", observation()), *complete_reports(run="run-b")])) == []


@pytest.mark.parametrize("override", [{"no_rows": False}, {"verified": False}, {"when": "setup"}, {"when": "teardown"}])
def test_unverified_or_writing_refusal_is_not_a_proof(override):
    assert list(passing_observations([line("CJSPY2", observation(**override)), *complete_reports()])) == []


def test_one_key_and_creator_proof_does_not_discharge_siblings():
    other = "analytics.tasks_connection::refresh"
    live = {SITE: ("analytics_connections", "devices")}
    data = build([("one.log", [line("CJSPY2", observation()), *complete_reports()])], live, lambda _: (ROOT, other))
    credited = join_id(SITE, "analytics_connections", ROOT, "http")
    assert data["joins"][credited]["refused"] == [{"log": "one.log", "run": "run-a", "nodeid": NODE}]
    assert len(data["joins"]) == 4
    assert len(data["gaps"]) == 4  # even the credited tuple still needs admission AND last-slot
    assert all(not row["refused"] for identity, row in data["joins"].items() if identity != credited)


def test_pruning_removes_only_pins_with_all_proof_phases(tmp_path):
    complete = join_id(SITE, "analytics_connections", ROOT, "http")
    incomplete = join_id(SITE, "devices", ROOT, "http")
    unpinned = join_id(SITE, "boxes", ROOT, "http")
    gone = join_id(SITE, "old_key", ROOT, "http")
    log = [line("CJSPY2", observation()), line("CJSPY2", observation(phase="last_slot", refusal=None)),
           line("CJSPY2", observation(key="devices", phase="admitted", refusal=None)), *complete_reports()]
    data = build([("passing.log", log)], {SITE: ("analytics_connections", "devices", "boxes")}, lambda _: (ROOT,))
    path = tmp_path / "open_gaps.json"
    path.write_text(json.dumps({"pins": {"creator_join_gaps": list(map(json.dumps, (complete, incomplete, gone))),
                                        "http_boundary_missing": ["untouched"]}}), encoding="utf-8")
    assert set(data["gaps"]) == {incomplete, unpinned}
    assert prune_proven_pins(data, path) == 1
    assert json.loads(path.read_text(encoding="utf-8"))["pins"] == {
        "creator_join_gaps": list(map(json.dumps, (incomplete, gone))),
        "http_boundary_missing": ["untouched"],
    }


def test_teardown_failure_invalidates_call_observation():
    lines = [line("CJSPY2", observation()), report(when="setup"), report(), report(outcome="failed", when="teardown")]
    assert list(passing_observations(lines)) == []


def test_interrupted_run_without_teardown_cannot_credit_a_completed_call():
    assert list(passing_observations([line("CJSPY2", observation()), report(when="setup"), report()])) == []


def test_full_passing_run_does_not_credit_a_different_parameter_instance():
    rows = [line("CJSPY2", observation()), line("CJSPY2", observation(nodeid=NODE.replace("browser", "android"))),
            *complete_reports()]
    assert [row["nodeid"] for row in passing_observations(rows)] == [NODE]


def test_spy_rejects_a_directory_batch(tmp_path):
    with pytest.raises(AssertionError, match="explicit test FILES"):
        explicit_batch([str(tmp_path)])


def test_spy_accepts_named_files_and_preserves_parameter_selector(tmp_path):
    path = tmp_path / "test_quota.py"
    path.write_text("", encoding="utf-8")
    assert explicit_batch([str(path) + "::test_boundary[native]", "-rA"]) == [str(path)]


@pytest.mark.django_db
def test_a_typed_http_refusal_that_writes_a_row_is_never_credited():
    from rest_framework.response import Response
    from apps.audit.models import AuditLog
    from apps.analytics.models import AnalyticsConnection
    from tests.return_helpers import make_space
    from tests.census.creator_observations_census_D01 import ATTEMPT, quota_attempt
    space = make_space("d01-spy-negative-write")
    def wrong_refusal():
        AnalyticsConnection.objects.create(makerspace=space, metabase_url="https://wrong.example.test")
        return Response({"code": "analytics_connections_quota_reached"}, status=409)
    with pytest.raises(AssertionError, match="quota refusal changed"):
        quota_attempt(wrong_refusal, key="analytics_connections", phase="refused", status=409,
            code="analytics_connections_quota_reached", querysets=(AnalyticsConnection.objects.all(), AuditLog.objects.all()))
    assert ATTEMPT.get() is None

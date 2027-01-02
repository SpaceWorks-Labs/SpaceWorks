"""The automatic HTTP observer must earn exact creator credit, never infer it from failure."""
import pytest
from rest_framework.response import Response

from tests.census import http_observer_census_D01 as observer
from tests.census.creator_observations_census_D01 import ATTEMPT

pytestmark = [pytest.mark.area_api_contract, pytest.mark.area_platform]


@pytest.fixture
def attempt(monkeypatch):
    candidates, published = [], []
    token = ATTEMPT.set(candidates)
    state_token = observer.HTTP_ATTEMPT.set((token, {"domain": "kept"}, candidates, 201))
    depth_token = observer.HTTP_DEPTH.set(1)
    monkeypatch.setattr(observer, "database_snapshot", lambda: {"domain": "kept"})
    monkeypatch.setattr(observer, "publish", lambda candidate, phase, **kw: published.append((candidate["key"], phase)))
    try:
        yield candidates, published
    finally:
        if ATTEMPT.get() is candidates:
            ATTEMPT.reset(token)
        observer.HTTP_ATTEMPT.reset(state_token)
        observer.HTTP_DEPTH.reset(depth_token)


def candidate(refusal=None):
    return {"key": "analytics_connections", "refusal": refusal}


@pytest.mark.parametrize("status,code", [(400, "invalid"), (409, "fixture_conflict"), (500, "error"), (503, "unavailable")])
def test_an_unrelated_http_failure_never_becomes_a_quota_proof(attempt, status, code):
    candidates, published = attempt
    candidates.append(candidate([409, "analytics_connections_quota_reached"]))
    observer.end(Response({"code": code}, status=status))
    assert published == []
    assert ATTEMPT.get() is None and observer.HTTP_ATTEMPT.get() is None


def test_correct_typed_refusal_still_needs_unchanged_domain_rows(attempt, monkeypatch):
    candidates, published = attempt
    candidates.append(candidate([409, "analytics_connections_quota_reached"]))
    monkeypatch.setattr(observer, "database_snapshot", lambda: {"domain": "rewritten"})
    observer.end(Response({"code": "analytics_connections_quota_reached"}, status=409))
    assert published == []


def test_exact_typed_refusal_with_no_rows_credits_only_its_actual_key(attempt):
    candidates, published = attempt
    candidates.extend([candidate([409, "analytics_connections_quota_reached"]),
                       {"key": "devices", "refusal": [409, "devices_quota_reached"]}])
    observer.end(Response({"code": "analytics_connections_quota_reached"}, status=409))
    assert published == [("analytics_connections", "refused")]


def test_unhandled_exception_cleans_up_without_credit(attempt):
    candidates, published = attempt
    candidates.append(candidate([409, "analytics_connections_quota_reached"]))
    observer.end()
    assert published == [] and ATTEMPT.get() is None and observer.HTTP_ATTEMPT.get() is None


def test_fixture_phase_does_not_even_start_a_snapshot(monkeypatch):
    monkeypatch.setattr(observer, "current_test", lambda: None)
    monkeypatch.setattr(observer, "database_snapshot", lambda: pytest.fail("fixture is not a proof"))
    token = observer.HTTP_DEPTH.set(0)
    try:
        observer.begin()
        observer.end()
        assert observer.HTTP_ATTEMPT.get() is None
    finally:
        observer.HTTP_DEPTH.reset(token)


def test_success_status_comes_from_the_declared_contract():
    from drf_spectacular.utils import extend_schema, OpenApiResponse
    class View:
        @extend_schema(responses={201: OpenApiResponse(description="Created"), 409: OpenApiResponse(description="Quota")})
        def post(self):
            pass
    assert observer.expected_success(View(), "POST") == 201


def test_ambiguous_success_is_a_gap_instead_of_an_observed_status_oracle():
    from drf_spectacular.utils import extend_schema, OpenApiResponse
    class View:
        @extend_schema(responses={200: OpenApiResponse(description="Reused"), 201: OpenApiResponse(description="Created")})
        def post(self):
            pass
    assert observer.expected_success(View(), "POST") is None

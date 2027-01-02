"""Which failures of a series run are a space limit (no database)."""
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from rest_framework.exceptions import ValidationError

from apps.managed_hosting.space_quotas import SpaceQuotaReached
from apps.operations.scheduled_skip_notices import (
    generation_error_code,
    is_limit_refusal,
    series_failure_reason,
    with_reason,
)


def test_a_limit_refusal_is_told_apart_from_a_broken_rule():
    assert is_limit_refusal(SpaceQuotaReached("events_monthly", 1))
    assert is_limit_refusal(ValidationError({"limit": "full", "code": "limit_reached"}, code="limit_reached"))
    assert not is_limit_refusal(ValidationError({"recurrence_rule": "too dense"}, code="invalid"))
    assert not is_limit_refusal(RuntimeError("bad rule"))


def test_a_limit_and_a_later_different_fault_record_different_codes():
    limit = ValidationError({"limit": "full", "code": "limit_reached"}, code="limit_reached")
    dense = ValidationError({"recurrence_rule": "too dense"}, code="recurrence_candidate_limit")
    other = ValidationError({"starts_at": "wrong"})
    codes = [generation_error_code(exc) for exc in (limit, dense, other, ValueError("x"))]
    assert codes == ["limit_reached", "recurrence_candidate_limit", "invalid", "ValueError"]
    assert generation_error_code(SpaceQuotaReached("events_monthly", 1)) == "monthly_limit_reached"
    assert not is_limit_refusal(dense)


def test_event_managers_see_the_series_alert():
    from apps.audit import areas
    assert areas.EVENTS in areas.areas_for_action("event.series_generation_failed")


@pytest.fixture
def no_locale_lookup(monkeypatch):
    monkeypatch.setattr("apps.operations.scheduled_skip_notices.override_for", lambda **kwargs: nullcontext())


@pytest.mark.parametrize(("code", "advice"), [
    ("limit_reached", "Finish or cancel events"),
    ("monthly_limit_reached", "It starts again on"),
    ("plan_limit_reached", "change the plan"),
    ("plan_monthly_limit_reached", "It starts again on"),
])
def test_the_advice_of_a_stopped_series_fits_the_kind_of_limit(no_locale_lookup, code, advice):
    series = SimpleNamespace(makerspace=SimpleNamespace(timezone="Europe/Berlin", default_language="en"),
                             last_generation_error_code=code)
    text = series_failure_reason(series)
    assert advice in text and ("Finish" in text) == (code == "limit_reached")
    mail = with_reason({"subject": "s", "text_body": "Event.\n", "html_body": ""}, series)
    assert mail["text_body"] == f"Event.\n{text}\n"


def test_a_fault_that_is_no_limit_gets_no_reason_line(no_locale_lookup):
    series = SimpleNamespace(makerspace=SimpleNamespace(timezone="UTC", default_language="en"),
                             last_generation_error_code="ValueError")
    rendered = {"text_body": "Event.", "html_body": ""}
    assert with_reason(rendered, series) is rendered

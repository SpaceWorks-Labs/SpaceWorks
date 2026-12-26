"""Which failures of a series run are a space limit (no database)."""
from rest_framework.exceptions import ValidationError

from apps.managed_hosting.space_quotas import SpaceQuotaReached
from apps.operations.scheduled_skip_notices import generation_error_code, is_limit_refusal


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
    assert generation_error_code(SpaceQuotaReached("events_monthly", 1)) == "limit_reached"
    assert not is_limit_refusal(dense)


def test_event_managers_see_the_series_alert_and_its_source_is_events():
    from apps.audit import areas
    from apps.integrations.notification_catalog_sources import emit_source

    assert areas.EVENTS in areas.areas_for_action("event.series_generation_blocked")
    assert emit_source("event.series_generation_blocked") == "events"

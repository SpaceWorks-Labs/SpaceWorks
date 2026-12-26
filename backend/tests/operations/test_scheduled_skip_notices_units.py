"""Which failures of a series run are a space limit (no database)."""
from rest_framework.exceptions import ValidationError

from apps.managed_hosting.space_quotas import SpaceQuotaReached
from apps.operations.scheduled_skip_notices import is_limit_refusal


def test_a_limit_refusal_is_told_apart_from_a_broken_rule():
    assert is_limit_refusal(SpaceQuotaReached("events_monthly", 1))
    assert is_limit_refusal(ValidationError({"limit": "full", "code": "limit_reached"}, code="limit_reached"))
    assert not is_limit_refusal(ValidationError({"recurrence_rule": "too dense"}, code="invalid"))
    assert not is_limit_refusal(RuntimeError("bad rule"))

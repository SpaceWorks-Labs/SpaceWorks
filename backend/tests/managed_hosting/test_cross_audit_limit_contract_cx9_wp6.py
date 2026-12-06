"""The plan switch is dormant before any database query for every registered plan key."""
from types import SimpleNamespace

import pytest
from rest_framework.exceptions import ValidationError

from apps.managed_hosting import enforcement
from apps.managed_hosting.plans import validate_limits

pytestmark = pytest.mark.area_platform


@pytest.mark.django_db
def test_disabled_plans_all_hooks_and_keys_perform_zero_queries(settings, django_assert_num_queries):
    settings.MANAGED_PLANS_ENABLED = False
    space = SimpleNamespace(pk=123, resource_limit_overrides={})
    with django_assert_num_queries(0):
        for key in sorted(enforcement.PLAN_LIMIT_KEYS):
            assert enforcement.plan_limit(space, key) is enforcement.NOT_SET
            assert enforcement.plan_name_for_limit(space, key) is None
        for key in sorted(enforcement.MONTHLY_KEYS):
            assert enforcement.monthly_refusal(space, key, adding=1) is None
            assert enforcement.check_monthly(space, key, adding=1) is None
        assert enforcement.disallowed_modules(space, ["events", "bookings"]) == []


@pytest.mark.parametrize("value", [0, 1, -1, None])
def test_each_plan_key_accepts_zero_one_or_explicit_unlimited(value):
    for key in sorted(enforcement.PLAN_LIMIT_KEYS):
        assert validate_limits({key: value}) == {key: value}


@pytest.mark.parametrize("value", [True, False, -2, 1.5, "1"])
def test_each_plan_key_refuses_wrong_type_or_negative_without_coercion(value):
    for key in sorted(enforcement.PLAN_LIMIT_KEYS):
        with pytest.raises(ValidationError) as error:
            validate_limits({key: value})
        assert error.value.status_code == 400
        assert error.value.get_codes() == {"limits": "invalid"}
        assert str(error.value.detail["limits"]) == f"{key}: use a whole number, -1 or null."

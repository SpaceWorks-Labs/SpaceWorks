"""Registry-wide zero/N/N+1 gate tests against real counters, without providers.

The module world is immutable: only a shallow copy's effective overrides change.
No counter, permission, scope, lock or exception handler is monkeypatched.
"""
from copy import copy
from decimal import Decimal

import pytest
from django.db import transaction
from rest_framework.exceptions import APIException
from rest_framework.views import exception_handler

from apps.audit.models import AuditLog
from apps.makerspaces.limits import check_quota
from apps.makerspaces.limits_usage import _COUNTERS
from apps.makerspaces.models import Makerspace
from apps.managed_hosting import extra_quotas as eq, platform_limits as pl, space_quotas as sq
from tests.census.quota_contracts_census_D01 import (
    MONTHLY_CODES, assert_registry_partition, key_groups, parameters,
)
from tests.return_helpers import make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_api_contract, pytest.mark.area_platform]
GROUPS = key_groups()


@pytest.fixture(scope="module")
def quota_world(django_db_setup, django_db_blocker):
    # An outer rollback keeps the once-built tenant out of other modules' worlds.
    with django_db_blocker.unblock(), transaction.atomic():
        space = make_space("census-d01-quota-world")
        yield space
        transaction.set_rollback(True)


@pytest.fixture(autouse=True)
def independent_limits(settings):
    settings.MANAGED_PLANS_ENABLED = False
    settings.PLATFORM_DOMAIN_SUFFIX = ""


def with_limit(space, key, limit):
    value = copy(space)
    value.resource_limit_overrides = {key: limit}
    return value


def snapshot(space):
    return (Makerspace.objects.values().get(pk=space.pk),
            tuple(AuditLog.objects.order_by("pk").values_list("pk", flat=True)))


def refused(call, status, code):
    with pytest.raises(APIException) as failure:
        call()
    # DRF's renderer preserves the actual typed payload. Avoid the workflow
    # wrapper here: monthly refusals deliberately notify managers at that layer.
    response = exception_handler(failure.value, {})
    assert response.status_code == status
    assert str(response.data["code"]) == code
    return response


def test_every_registered_limit_has_exactly_one_boundary_contract(record_property):
    groups = assert_registry_partition()
    for name, keys in groups.items():
        record_property("D01_quota_" + name, len(keys))


@pytest.mark.parametrize("key", parameters(GROUPS["numeric_counter"]))
def test_numeric_counter_zero_last_slot_and_one_more_are_exact(quota_world, key):
    space, previous = quota_world, snapshot(quota_world)
    used = _COUNTERS[key](space)
    zero = with_limit(space, key, 0)
    refused(lambda: check_quota(zero, key), 400, "limit_reached")
    maximum = with_limit(space, key, used + 1)
    assert check_quota(maximum, key, adding=1) is None
    response = refused(lambda: check_quota(maximum, key, adding=2), 400, "limit_reached")
    assert str(response.data["detail"]) == str(response.data["limit"])
    assert _COUNTERS[key](space) == used
    assert snapshot(space) == previous


@pytest.mark.parametrize("key", parameters(GROUPS["extra_counter"]))
def test_extra_counter_zero_last_slot_and_one_more_are_exact(quota_world, key):
    space, previous = quota_world, snapshot(quota_world)
    used = eq.extra_used(space, key)
    response = refused(lambda: eq.check_extra_quota(with_limit(space, key, 0), key),
                       409, f"{key}_quota_reached")
    assert str(response.data["limit"]) == "0"
    maximum = with_limit(space, key, used + 1)
    assert eq.check_extra_quota(maximum, key, adding=1) is None
    response = refused(lambda: eq.check_extra_quota(maximum, key, adding=2),
                       409, f"{key}_quota_reached")
    assert str(response.data["limit"]) == str(used + 1)
    assert eq.extra_used(space, key) == used
    assert snapshot(space) == previous


@pytest.mark.parametrize("key", parameters(GROUPS["monthly"]))
def test_monthly_zero_exact_capacity_then_one_more_have_the_decided_code(quota_world, key):
    space, previous = quota_world, snapshot(quota_world)
    used = sq.quota_used(space, key, currency="usd")
    response = refused(lambda: sq.check_space_quota(with_limit(space, key, 0), key, currency="usd"),
                       409, MONTHLY_CODES[key])
    assert str(response.data["limit"]) == "0"
    maximum = with_limit(space, key, int(used) + 1)
    assert sq.check_space_quota(maximum, key, adding=1, currency="usd") is None
    step = Decimal("0.01") if key.endswith("amount") else 1
    response = refused(lambda: sq.check_space_quota(maximum, key, adding=1 + step, currency="usd"),
                       409, MONTHLY_CODES[key])
    assert str(response.data["limit"]) == str(int(used) + 1)
    assert sq.quota_used(space, key, currency="usd") == used
    assert snapshot(space) == previous


@pytest.mark.parametrize("key", parameters(GROUPS["platform_refusal"]))
def test_platform_credentials_zero_exact_capacity_and_one_more_return_exact_refusal(quota_world, key):
    space, previous = quota_world, snapshot(quota_world)
    used = pl.platform_used(space, key, currency="usd")
    zero = with_limit(space, key, 0)
    expected = f"This space has used the {pl.LABELS[key]} allowed by the platform (0)."
    assert pl.platform_refusal(zero, key, adding=1, currency="usd") == expected
    cap = int(used) + 1
    maximum = with_limit(space, key, cap)
    assert pl.platform_refusal(maximum, key, adding=1, currency="usd") is None
    step = Decimal("0.01") if key.endswith("amount") else 1
    expected = f"This space has used the {pl.LABELS[key]} allowed by the platform ({cap})."
    assert pl.platform_refusal(maximum, key, adding=1 + step, currency="usd") == expected
    assert pl.platform_used(space, key, currency="usd") == used
    assert snapshot(space) == previous

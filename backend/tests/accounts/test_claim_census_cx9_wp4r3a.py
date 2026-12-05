"""Exact HTTP refusal census, derived from the live claim route/policy registries."""
import re
from functools import lru_cache
from uuid import UUID

import pytest
from django.core.cache import cache
from django.db import connection
from django.urls import get_resolver, reverse

from apps.accounts.claim_route_guard import validate_claim_route_matrix
from apps.accounts.claim_route_inspection import flatten_claim_routes, handled_methods
from apps.accounts.claim_route_types import Refused
from apps.accounts.claim_routes import CLAIM_ROUTES
from apps.accounts.models import DeviceGrant, MemberClaimCode, User
from apps.audit.models import AuditLog
from apps.makerspaces.models import MakerspaceMembership
from tests.accounts.claim_helpers_p7 import redeemed_claim
from tests.modules.test_switch_matrix_objects_rest_support import _no_write

pytestmark = [pytest.mark.django_db, pytest.mark.area_auth,
              pytest.mark.area_member_accounts, pytest.mark.area_tenancy]


@lru_cache(maxsize=1)
def routes():
    found, errors = flatten_claim_routes(get_resolver().url_patterns)
    assert errors == []
    return {row.view_name: row for row in found}


def kwargs_for(route, space):
    """Read ancestor converters too; a flat reverse_dict loses namespaced paths."""
    values = {}
    for converter, name in re.findall(r"<(?:(\w+):)?(\w+)>", route.path):
        if name == "makerspace_id":
            value = space.pk
        elif name in {"makerspace_slug", "space_slug"}:
            value = space.slug
        elif converter == "uuid":
            value = UUID(int=1)
        elif converter == "int":
            value = 987654
        else:
            value = "example"
        values[name] = value
    return values


def snapshot():
    return (
        list(User.objects.order_by("pk").values()),
        list(MemberClaimCode.objects.order_by("pk").values()),
        list(DeviceGrant.objects.order_by("pk").values()),
        list(MakerspaceMembership.all_tracks.order_by("pk").values()),
        list(AuditLog.objects.order_by("pk").values()),
    )


def test_live_methods_have_exact_policy_coverage_without_stale_entries():
    inspected = validate_claim_route_matrix()
    live = {(row.view_name, method) for row in inspected for method in handled_methods(row)}
    assert live == set(CLAIM_ROUTES)
    assert set(routes()) == {row.view_name for row in inspected}


@pytest.mark.parametrize("prefix", ["/api/v1/auth/", "/api/v1/member/"])
def test_every_refused_auth_or_member_operation_has_exact_error_and_no_write(prefix, settings):
    settings.MEMBER_CLAIM_SESSION_TTL_SECONDS = 3600
    harness = redeemed_claim("r3a-auth" if "/auth/" in prefix else "r3a-member")
    cases = {(name, method) for (name, method), policy in CLAIM_ROUTES.items()
             if isinstance(policy, Refused) and routes()[name].path.startswith(prefix)}
    assert cases
    before, visited = snapshot(), set()
    for name, method in sorted(cases):
        route = routes()[name]
        url = reverse(name, kwargs=kwargs_for(route, harness.space))
        cache.clear()
        # A refused proof must fail before serializers, key custody, workflow or audit.
        with connection.execute_wrapper(_no_write):
            response = harness.claim_client.generic(method, url, b"{}", content_type="application/json")
        assert response.status_code == 403, (name, method, response.data)
        assert response.data["code"] == "permission_denied", (name, method, response.data)
        visited.add((name, method))
    assert visited == cases
    assert snapshot() == before

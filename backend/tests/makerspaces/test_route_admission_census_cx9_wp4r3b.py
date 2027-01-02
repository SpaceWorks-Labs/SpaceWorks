"""Census every protected membership/card/programme URL method, once per identity."""
from functools import lru_cache

import pytest
from django.urls import get_resolver
from rest_framework.permissions import AllowAny
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.makerspaces.models import MakerspaceMembership
from tests.modules.switch_matrix_helpers import MODULE_KEYS, _methods, _walk, fill, live_space
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.stage4.helpers import bearer_client

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership]
FAMILIES = ("membership", "member_card", "member_unit", "admission", "guest_pass",
            "day_pass", "minor", "guardian", "waiver", "volunteer", "community")


# Decision 2364: a restricted or suspended person may still read and withdraw an erasure request staff recorded.
# The person of this census has none and is no member here, so these routes answer that and still change nothing.
ERASURE = "/api/v1/member/makerspaces/<int:makerspace_id>/erasure-requests"
ADMITTED = {(ERASURE, "GET"): (404, "not_found"), (ERASURE, "POST"): (403, "permission_denied"),
            (ERASURE + "/<int:request_id>/withdraw", "POST"): (404, "not_found")}


def owns(module):
    if module.startswith(("apps.card_designs.", "apps.id_programmes.")):
        return True
    return module.startswith(("apps.makerspaces.", "apps.admin_api.")) and any(
        word in module.rsplit(".", 1)[-1] for word in FAMILIES)


@lru_cache(maxsize=1)
def routes():
    result = set()
    for template, entry in _walk(get_resolver().url_patterns):
        path = "/" + template.lstrip("^")
        cls = getattr(entry.callback, "cls", None)
        if not path.startswith("/api/") or cls is None or not owns(cls.__module__):
            continue
        permissions = cls.permission_classes
        if not permissions or any(issubclass(p, AllowAny) for p in permissions):
            continue  # Anonymous public projections are tested by their owning public suites.
        assert {p.__name__ for p in permissions} <= {
            "IsAuthenticated", "IsActiveStaff", "IsActiveSuperAdmin"}, (path, permissions)
        assert "(?" not in path and "$" not in path, "Add converter support for this new route"
        result.update((path, method) for method in _methods(entry.callback))
    return tuple(sorted(result))


def test_census_contains_all_protected_membership_engines_and_no_unassigned_shard():
    inventory = set(routes())
    assert inventory
    assert set().union(*(set(routes()[shard::4]) for shard in range(4))) == inventory
    assert sum(len(routes()[shard::4]) for shard in range(4)) == len(inventory)
    for family in ("membership", "member-card", "id-programme"):
        assert any(family in path for path, _ in inventory), family


@pytest.mark.parametrize("shard", range(4))
@pytest.mark.parametrize("identity", ["anonymous", "restricted", "suspended"])
def test_all_protected_methods_reject_ineligible_account_without_domain_changes(shard, identity):
    space = live_space("membership-route-census", MODULE_KEYS)
    actor = User.objects.create_user(username="membership-census-person", access_status="active")
    client = APIClient() if identity == "anonymous" else bearer_client(actor)
    if identity != "anonymous":
        User.objects.filter(pk=actor.pk).update(access_status=identity)
    expected = (401, "not_authenticated" if identity == "anonymous" else "account_" + identity)
    before = (list(MakerspaceMembership.all_tracks.order_by("pk").values()),
              list(AuditLog.objects.order_by("pk").values()))
    cases = routes()[shard::4]
    assert cases
    assert len(cases) <= 150, "Split the growing route census into more shards"
    visited = set()
    for template, method in cases:
        with no_domain_writes():
            response = getattr(client, method.lower())(fill(template, space), {}, format="json")
        answer = expected if identity == "anonymous" else ADMITTED.get((template, method), expected)
        assert (response.status_code, response.data["code"]) == answer, (template, method, identity)
        assert (list(MakerspaceMembership.all_tracks.order_by("pk").values()),
                list(AuditLog.objects.order_by("pk").values())) == before
        visited.add((template, method))
    assert visited == set(cases), "Every newly resolved method must pass the identity contract"

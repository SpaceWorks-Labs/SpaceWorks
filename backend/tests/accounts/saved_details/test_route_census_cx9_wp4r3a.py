"""The real saved-details provider supplies every method in the access census."""
from uuid import UUID

import pytest
from django.core.cache import cache
from django.db import connection
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.claim_route_inspection import flatten_routes, handled_methods
from apps.accounts.models import User
from apps.accounts.saved_details import urls
from apps.accounts.saved_details.models import (
    AccountSavedDetailsExportJob, MemberSavedAsset, MemberSavedDetail,
    SavedDetailCommandReceipt, SavedDetailUpdateIntent,
)
from apps.audit.models import AuditLog
from tests.accounts.ua1_helpers import merged_shell, platform
from tests.modules.test_switch_matrix_objects_rest_support import _no_write

pytestmark = [pytest.mark.django_db, pytest.mark.area_auth,
              pytest.mark.area_member_accounts, pytest.mark.area_tenancy]


def operations():
    rows, errors = flatten_routes(urls.urlpatterns)
    assert errors == []
    result = [(row, method) for row in rows for method in sorted(handled_methods(row) - {"OPTIONS"})]
    assert result
    assert len(result) == len({(row.view_name, method) for row, method in result})
    return result


def snapshot():
    models = (User, MemberSavedAsset, MemberSavedDetail, SavedDetailCommandReceipt,
              SavedDetailUpdateIntent, AccountSavedDetailsExportJob, AuditLog)
    return {model._meta.label: list(model.objects.order_by("pk").values()) for model in models}


@pytest.mark.parametrize("principal", ["anonymous", "platform", "restricted", "suspended",
                                      "inactive", "walk_in", "merged", "api_client"])
def test_every_provider_method_refuses_ineligible_identity_without_dml(owner, principal):
    actor = owner
    if principal == "anonymous":
        actor = None
    elif principal == "platform":
        actor = platform("vault-r3a-platform")
    elif principal == "merged":
        survivor = User.objects.create_user(username="vault-r3a-survivor")
        actor = merged_shell(owner, survivor)
    elif principal != "api_client":
        changes = ({"access_status": principal} if principal in {"restricted", "suspended"}
                   else {"is_active": False} if principal == "inactive" else {"is_walk_in": True})
        User.objects.filter(pk=owner.pk).update(**changes)
        owner.refresh_from_db()
    factory, visited = APIRequestFactory(), set()
    cases, before = operations(), snapshot()
    for row, method in cases:
        cache.clear()
        request = factory.generic(method, "/api/v1/member/saved-details/", b"{}",
                                  content_type="application/json")
        if actor is not None:
            # Isolate the provider's second owner check even if JWT authentication is bypassed.
            force_authenticate(request, user=actor)
        if principal == "api_client":
            request.api_client = object()
        kwargs = {name: UUID(int=1) if converter.__class__.__name__ == "UUIDConverter"
                  else 987654 if converter.__class__.__name__ == "IntConverter" else "institution"
                  # ClaimRoute.pattern is a URLPattern; its pattern owns converters.
                  for name, converter in row.pattern.pattern.converters.items()}
        with connection.execute_wrapper(_no_write):
            response = row.callback(request, **kwargs)
        expected = (401, "not_authenticated") if actor is None else (403, "permission_denied")
        assert (response.status_code, str(response.data["code"])) == expected, (row.view_name, method)
        assert response["Cache-Control"] == "private, no-store"
        assert response["Vary"] == "Authorization, Cookie"
        visited.add((row.view_name, method))
    assert visited == {(row.view_name, method) for row, method in cases}
    assert snapshot() == before


def test_provider_operation_census_stays_equal_to_the_mounted_live_methods():
    from django.urls import get_resolver

    mounted, errors = flatten_routes(get_resolver().url_patterns,
                                     include_path=lambda path: path.startswith("api/v1/member/saved-details/"))
    assert errors == []
    assert {(row.view_name, method) for row in mounted for method in handled_methods(row)} == {
        (row.view_name, method) for row, _ in operations() for method in handled_methods(row)
    }

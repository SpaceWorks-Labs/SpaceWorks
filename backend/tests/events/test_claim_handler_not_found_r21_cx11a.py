"""Claim guards keep framework hooks; member handlers keep canonical concealment."""
import pytest
from django.utils.translation import gettext
from rest_framework.test import APIRequestFactory, force_authenticate
from rest_framework.views import APIView

from apps.events.contributions.api_common import ProgrammeView
from apps.events.contributions.errors import ProgrammeError
from tests.events.ticketing_helpers import account

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


def test_claim_routes_keep_framework_exception_handler_and_all_registry_guards():
    from apps.accounts.claim_route_guard import validate_claim_route_matrix
    from apps.accounts.checks import check_delegated_routes
    from apps.apiclients.scope_registry import validate_registry
    assert ProgrammeView.handle_exception is APIView.handle_exception
    validate_claim_route_matrix()
    assert check_delegated_routes() == []
    validate_registry()


@pytest.mark.parametrize("method", ["get", "post", "patch", "delete"])
@pytest.mark.parametrize("code,status", [("not_found", 404), ("feature_disabled", 404), ("invalid_input", 400)])
@pytest.mark.parametrize("admin", [False, True])
def test_authenticated_handler_normalizes_only_member_concealment(method, code, status, admin):
    def handler(self, request):
        assert request.user.pk == user.pk
        raise ProgrammeError(code, gettext("Not found."), status=status)
    view = type("HandlerProbe", (ProgrammeView,), {method: handler, "admin": admin})
    assert view.handle_exception is APIView.handle_exception
    user = account("canonical-claim-probe")
    request = getattr(APIRequestFactory(), method)("/probe")
    force_authenticate(request, user=user)
    response = view.as_view()(request)
    assert response.status_code == status
    expected = {"detail": "Not found.", "code": code}
    if code != "not_found" or admin:
        expected["fields"] = {}
    assert response.data == expected
    assert response["Cache-Control"] == "private, no-store"


def test_handler_translation_does_not_run_before_authentication():
    calls = []
    class MemberProbe(ProgrammeView):
        def get(self, request):
            calls.append(request.user)
            raise ProgrammeError("not_found", gettext("Not found."), status=404)
    response = MemberProbe.as_view()(APIRequestFactory().get("/probe"))
    assert response.status_code == 401
    assert response.data == {"detail": "Authentication credentials were not provided.", "code": "not_authenticated"}
    assert calls == []

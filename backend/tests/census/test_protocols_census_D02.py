"""Decision 581: classify no-input routes and assert non-DRF write behaviour.

Only discovered D02 protocols and the named docs-root example are enrolled here.
Other non-DRF input dimensions belong to D01; they gain no D02 exemption.
"""
import pytest
from django.test import Client
from rest_framework import serializers

from tests.census.adapters.d02_dispatch import contract_key
from tests.census.adapters.d02_preparation import input_contract
from tests.census.effects_census_D02 import effects, unchanged
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.census.input_inventory_census_D09 import operations
from tests.census.routes_census_D02 import mounted

pytestmark = [pytest.mark.django_db, pytest.mark.area_api_contract, pytest.mark.area_audit]
BODYLESS = tuple(op for op in operations() if op.view_key in {
    "apps.admin_api.views_membership_plan_archive.MembershipPlanArchiveView",
    "apps.events.views_short_links_admin.EventShortLinkView"})


@pytest.mark.parametrize("operation", BODYLESS, ids=lambda op: op.key)
def test_declared_bodyless_replay_actions_keep_no_input_drift_guard(operation):
    kind, schema, inspector = input_contract(operation)
    assert (kind, schema) == ("bodyless", None), operation.key
    assert inspector.get_request_serializer() is None


def test_bodyless_inventory_keeps_both_plan_commands_and_short_link():
    assert {(op.view_key, op.method) for op in BODYLESS} == {
        ("apps.admin_api.views_membership_plan_archive.MembershipPlanArchiveView", "POST"),
        ("apps.admin_api.views_membership_plan_archive.MembershipPlanArchiveView", "DELETE"),
        ("apps.events.views_short_links_admin.EventShortLinkView", "POST"),
    }


def non_drf_operations():
    live = {row.key for row in mounted()}
    return tuple(op for op in operations() if not hasattr(op.callback, "cls")
                 and (contract_key(op) in live or op.view_key == "config.urls.docs_root"))


NON_DRF = non_drf_operations()
PROTOCOL_REASONS = {
    "config.urls.docs_root": "config/urls.py::docs_root returns static HTML for every verb; no input or mutation (581).",
}


@pytest.mark.parametrize("operation", NON_DRF, ids=lambda op: op.key)
def test_each_non_drf_replay_candidate_has_an_exact_http_contract(operation):
    assert operation.view_key in PROTOCOL_REASONS, (operation.key, "Missing non-DRF behaviour oracle; never skip")
    # docs_root is an unrestricted Django function, so asserting 405 here would
    # contradict its real contract. Supply a real matching CSRF cookie/token.
    from django.conf import settings
    from django.middleware.csrf import get_token
    from django.test import RequestFactory
    client = Client(enforce_csrf_checks=True)
    csrf_request = RequestFactory().get(operation.path)
    token = get_token(csrf_request)
    client.cookies[settings.CSRF_COOKIE_NAME] = csrf_request.META["CSRF_COOKIE"]
    before = effects()
    first = client.generic(operation.method, operation.path, HTTP_X_CSRFTOKEN=token)
    assert first.status_code == 200
    assert first["Content-Type"] == "text/html"
    assert b'window.location.hash ? "/redoc/" : "/docs/"' in first.content
    assert dict(first.cookies) == {}
    unchanged(before)
    replay = client.generic(operation.method, operation.path, HTTP_X_CSRFTOKEN=token)
    assert (replay.status_code, replay.content) == (200, first.content)
    assert replay["Content-Type"] == "text/html"
    unchanged(before)


def test_non_drf_inventory_covers_every_discovered_write_method():
    assert {op.method for op in NON_DRF if op.view_key == "config.urls.docs_root"} == {
        "POST", "PUT", "PATCH", "DELETE"}
    assert {op.view_key for op in NON_DRF} == set(PROTOCOL_REASONS), "New non-DRF candidates need exact behaviour oracles"


def test_a_new_input_cannot_keep_the_bodyless_classification():
    from types import SimpleNamespace
    from drf_spectacular.utils import extend_schema
    from rest_framework.response import Response
    from rest_framework.views import APIView

    class NewInput(serializers.Serializer):
        operation_id = serializers.UUIDField()

    class Action(APIView):
        @extend_schema(request=NewInput, responses={200: NewInput})
        def post(self, request):
            return Response({})

    operation = SimpleNamespace(callback=Action.as_view(), method="POST", path="/classification", key="new-input")
    kind, schema, _inspector = input_contract(operation)
    assert (kind, schema) == ("input", NewInput)


def test_an_empty_serializer_is_asserted_bodyless_without_skipping():
    from types import SimpleNamespace
    from drf_spectacular.utils import extend_schema
    from rest_framework.response import Response
    from rest_framework.views import APIView

    class Empty(serializers.Serializer):
        server_value = serializers.CharField(read_only=True)

    class Action(APIView):
        @extend_schema(request=Empty, responses={200: Empty})
        def delete(self, request):
            return Response({})

    operation = SimpleNamespace(callback=Action.as_view(), method="DELETE", path="/empty", key="empty-input")
    kind, schema, inspector = input_contract(operation)
    assert (kind, schema) == ("bodyless", Empty)
    assert inspector.get_request_serializer() is Empty

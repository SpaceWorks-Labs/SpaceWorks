"""Factory contract tests; these synthetic routes certify no product state machine."""
from types import SimpleNamespace

import pytest
from django.contrib.auth.models import AnonymousUser
from django.test import override_settings
from django.urls import path
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.test import APIClient
from rest_framework.views import APIView

from tests.census.adapters.d10_factory import AdapterGap, prepare
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_api_contract]


class BodylessView(APIView):
    authentication_classes = []
    permission_classes = []

    @extend_schema(request=None)
    def post(self, request):
        return Response({"method": request.method})

    delete = post


class InputSerializer(serializers.Serializer):
    count = serializers.IntegerField(min_value=1, max_value=2)


class InputView(BodylessView):
    @extend_schema(request=InputSerializer)
    def post(self, request):
        serializer = InputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(serializer.validated_data)


class MisdeclaredInputView(BodylessView):
    @extend_schema(request=None)
    def post(self, request):
        return Response({"count": request.data.get("count")})


urlpatterns = [path("bodyless", BodylessView.as_view()), path("input", InputView.as_view()),
               path("misdeclared", MisdeclaredInputView.as_view())]


@pytest.mark.parametrize("method", ["POST", "DELETE"])
@override_settings(ROOT_URLCONF=__name__)
def test_explicit_no_input_dispatch_has_zero_body_bytes_and_rejects_supplied_values(method):
    world = SimpleNamespace(actor=AnonymousUser(), client=APIClient())
    case = prepare(world, "/bodyless", method)
    assert (case.input_kind, case.body, case.serializer) == ("no_input", None, None)
    response = case.send()
    assert response_pair(response) == (200, None)
    assert response.data == {"method": method}
    # Observe bytes outside the handler: echoing request.body makes that handler
    # an input consumer to the conservative shared call-graph detector.
    assert response.wsgi_request.body == b""
    with pytest.raises(AdapterGap) as failure:
        prepare(world, "/bodyless", method, values={"count": 1})
    assert str(failure.value) == f"{method} /bodyless: declared bodyless command received input"


@override_settings(ROOT_URLCONF=__name__)
def test_gaining_a_request_schema_changes_classification_and_keeps_full_validation():
    world = SimpleNamespace(actor=AnonymousUser(), client=APIClient())
    case = prepare(world, "/input", values={"count": 1})
    assert (case.input_kind, case.body) == ("fields", {"count": 1})
    assert case.serializer.partial is False
    response = case.send()
    assert response_pair(response) == (200, None)
    assert response.data == {"count": 1}
    with pytest.raises(AdapterGap) as failure:
        prepare(world, "/input", values={"count": 0})
    assert str(failure.value) == "POST /input: domain values required: {'count': ['min_value']}"


@override_settings(ROOT_URLCONF=__name__)
def test_bodyless_annotation_cannot_hide_a_handler_that_gains_input():
    world = SimpleNamespace(actor=AnonymousUser(), client=APIClient())
    with pytest.raises(AdapterGap) as failure:
        prepare(world, "/misdeclared")
    owner = __name__ + ".MisdeclaredInputView"
    assert str(failure.value) == (
        f"POST /misdeclared [{owner}; {owner}]: bodyless annotation now consumes input; review schema")

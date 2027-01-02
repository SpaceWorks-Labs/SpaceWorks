"""Assert 581's bodyless classification and real non-DRF method contracts."""
from types import SimpleNamespace

import pytest
from django.conf import settings
from django.middleware.csrf import get_token
from django.test import Client, RequestFactory
from drf_spectacular.utils import extend_schema
from rest_framework import serializers as s
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.models import AuditLog
from apps.events.serializers_website_content import HttpLinkField
from apps.machines.public_detail_validation import validate_public_fields
from apps.payments.event_payouts.serializers import Integer as StrictInteger
from apps.payments.money_fields import MoneyField
from tests.census.adapters.d09_inputs import classify_input, classified_inventory
from tests.census.adapters.d09_non_drf import method_contract, method_path, non_drf_operations
from tests.census.adapters import d09_probes as probes
from tests.census.corpus_census_D09 import MARKUP, MEGABYTE
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.census.input_inventory_census_D09 import Operation, operations

pytestmark = pytest.mark.area_api_contract


@pytest.mark.parametrize("operation", classified_inventory()[1], ids=lambda op: op.key)
def test_bodyless_operations_have_asserted_no_input_contracts(operation):
    contract = classify_input(operation)
    assert contract.kind == "no_input", operation.key
    assert contract.fields == (), operation.key
    assert contract.reason.strip() and "\n" not in contract.reason


def test_every_operation_has_one_classification_including_every_non_drf_write_method():
    fields, bodyless, protocols, missing = classified_inventory()
    groups = [{op.key for op in group} for group in (fields, bodyless, protocols)] + [set(missing)]
    live = {op.key for op in (*operations(), *non_drf_operations())}
    assert sum(map(len, groups)) == len(live)
    assert set().union(*groups) == live
    methods = {}
    for op in non_drf_operations():
        methods.setdefault((op.path, op.name, op.view_key), set()).add(op.method)
    assert all(values == {"POST", "PUT", "PATCH", "DELETE"} for values in methods.values())
    assert all(reason for _kind, reason in missing.values())


@pytest.mark.django_db
@pytest.mark.parametrize("operation", classified_inventory()[2], ids=lambda op: op.key)
def test_non_drf_writes_have_exact_real_method_or_constant_response(operation):
    contract = method_contract(operation)
    assert contract is not None, operation.key
    client = Client(enforce_csrf_checks=True)
    # A real valid CSRF pair lets the actual method/response contract execute.
    # No authentication, middleware or permission check is replaced.
    token = get_token(RequestFactory().get("/"))
    client.cookies[settings.CSRF_COOKIE_NAME] = token
    previous = list(AuditLog.objects.order_by("pk").values())
    response = client.generic(operation.method, method_path(operation), MARKUP.encode("utf-8"),
                              content_type="application/json", HTTP_X_CSRFTOKEN=token)
    assert response.status_code == contract.status
    assert response.get("Allow", "") == contract.allow
    assert response["Content-Type"] == contract.content_type
    assert response.content == contract.body
    assert list(AuditLog.objects.order_by("pk").values()) == previous


class AddedInput(s.Serializer):
    note = s.CharField(max_length=40)


class BodylessView(APIView):
    @extend_schema(request=None)
    def post(self, request):
        return Response({"ok": True})


class InputAddedView(APIView):
    @extend_schema(request=AddedInput)
    def post(self, request):
        return Response(AddedInput(data=request.data).initial_data)


class ContradictoryView(APIView):
    @extend_schema(request=None)
    def post(self, request):
        return Response(request.data)


def local_operation(cls):
    return Operation("/d09-classifier", "POST", cls.__module__ + "." + cls.__qualname__, cls.as_view(), cls.__name__)


def test_adding_input_reenrolls_fields_and_contradictory_bodyless_annotations_fail():
    assert classify_input(local_operation(BodylessView)).kind == "no_input"
    added = classify_input(local_operation(InputAddedView))
    assert added.kind == "fields"
    assert added.fields == ((0, "note"),)
    with pytest.raises(AssertionError, match="request=None handler reads input"):
        classify_input(local_operation(ContradictoryView))


@pytest.mark.parametrize("field,code", [
    (s.IntegerField(), "max_string_length"), (MoneyField(), "max_string_length"),
    (StrictInteger(), "invalid"),
])
def test_number_length_contract_preserves_wrapped_and_strict_decoders(field, code):
    assert probes.numeric_text_code(field, MEGABYTE, "invalid") == code
    probes.assert_rejection(lambda: field.run_validation(MEGABYTE), 400, code)


def test_shared_probe_exercises_domain_link_and_validated_json_adapters():
    class Input(s.Serializer):
        map_url = HttpLinkField()
        public_fields = s.JSONField(validators=[validate_public_fields])

    operation = SimpleNamespace(key="D09 domain-field adapter regression")
    probes.text(operation, (Input,))
    probes.supported(operation, (Input,))

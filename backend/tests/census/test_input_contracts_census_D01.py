"""Regressions for the D01 applicability/fixture distinction (decision 581)."""
import pytest
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from tests.census.adapters.d01_classification import assert_no_input, classify, request_reads
from tests.census.input_inventory_census_D09 import Operation

pytestmark = pytest.mark.area_api_contract


class Empty(serializers.Serializer):
    pass


class Bounded(serializers.Serializer):
    title = serializers.CharField(min_length=1, max_length=8)


class FieldlessDispatcher(serializers.Serializer):
    def to_internal_value(self, data):
        return {"mode": data.get("mode")}


class DispatchAction(APIView):
    @extend_schema(request=FieldlessDispatcher)
    def post(self, request):
        serializer = FieldlessDispatcher(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(serializer.validated_data)


class EmptyAction(APIView):
    @extend_schema(request=None)
    def post(self, request):
        return Response(status=204)


class EmptyValidation(APIView):
    @extend_schema(request=Empty)
    def post(self, request):
        serializer = Empty(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(status=204)


class GainedInput(APIView):
    @extend_schema(request=Bounded)
    def post(self, request):
        serializer = Bounded(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(serializer.validated_data)


class RawBody(APIView):
    @extend_schema(request=None)
    def post(self, request):
        return Response({"bytes": len(request.body)})


def raw_helper(request):
    return request.body


class ForwardedBody(APIView):
    @extend_schema(request=None)
    def post(self, request):
        return Response({"bytes": len(raw_helper(request))})


def operation(view):
    return Operation("/census-d01/", "POST", view.__module__ + "." + view.__qualname__,
                     view.as_view(), "d01-contract-fixture")


@pytest.mark.parametrize("view", [EmptyAction, EmptyValidation])
def test_no_fields_is_an_asserted_classification(view):
    assert_no_input(classify(operation(view)))


def test_adding_a_field_reopens_boundary_obligations():
    assert_no_input(classify(operation(EmptyAction)))
    contract = classify(operation(GainedInput))
    assert contract.kind == "input"
    assert contract.errors == ()
    assert contract.variants
    with pytest.raises(AssertionError):
        assert_no_input(contract)


def test_fieldless_dispatcher_is_an_unresolved_input_contract():
    contract = classify(operation(DispatchAction))
    assert contract.kind == "input"
    assert contract.variants
    with pytest.raises(AssertionError):
        assert_no_input(contract)


@pytest.mark.parametrize("view", [RawBody, ForwardedBody])
def test_missing_or_stale_annotation_cannot_conceal_raw_input(view):
    assert request_reads(view.post) == frozenset({"body"})
    contract = classify(operation(view))
    assert contract.kind == "input"
    assert contract.errors == (("request_schema", "no_schema"),)


class EmptyRowsAction(APIView):
    @extend_schema(request=Empty(many=True, min_length=1, max_length=3))
    def post(self, request):
        return Response(status=204)


def test_empty_collection_children_do_not_hide_collection_boundaries():
    contract = classify(operation(EmptyRowsAction))
    assert contract.kind == "input"
    assert contract.errors == ()
    with pytest.raises(AssertionError):
        assert_no_input(contract)


def renamed_helper(inbound):
    return inbound.body


class RenamedRequest(APIView):
    @extend_schema(request=None)
    def post(self, incoming):
        alias = incoming
        return Response({"bytes": len(renamed_helper(inbound=alias))})


def test_request_aliases_and_renamed_helper_parameters_stay_input_obligations():
    assert request_reads(RenamedRequest.post) == frozenset({"body"})
    contract = classify(operation(RenamedRequest))
    assert contract.kind == "input"
    assert contract.errors == (("request_schema", "no_schema"),)

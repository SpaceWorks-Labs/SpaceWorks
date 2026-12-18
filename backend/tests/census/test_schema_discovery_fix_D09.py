"""Absent default getters are classified; broken getters and lazy fields fail."""
import pytest
from drf_spectacular.utils import extend_schema
from rest_framework import serializers as s
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from tests.census.input_inventory_census_D09 import Operation, request_schemas
from tests.census import test_serializer_fields_tree_fix_1 as probe

pytestmark = pytest.mark.area_api_contract


class Input(s.Serializer):
    name = s.CharField()


class HandlerInput(GenericAPIView):
    @extend_schema(request=Input)
    def post(self, request):
        return Response(Input(data=request.data).initial_data)


class NoDeclaredInput(GenericAPIView):
    @extend_schema(request=None)
    def post(self, request):
        return Response({"ok": True})


class BrokenGetter(HandlerInput):
    def get_serializer_class(self):
        raise AssertionError("custom getter is broken")


class BrokenFields(Input):
    def get_fields(self):
        raise TypeError("lazy field construction is broken")


class BrokenInput(GenericAPIView):
    @extend_schema(request=BrokenFields)
    def post(self, request):
        return Response({})


def operation(cls):
    return Operation("/d09-discovery/", "POST", cls.__module__ + "." + cls.__qualname__,
                     cls.as_view(), cls.__name__)


def test_annotated_handler_input_does_not_need_a_default_serializer_class():
    assert HandlerInput.serializer_class is None
    assert request_schemas(operation(HandlerInput)) == ((Input,), None)


def test_live_evidence_handler_keeps_its_declared_request_fields():
    from apps.evidence.serializers import EvidenceUrlRequestSerializer
    from apps.evidence.views import EvidenceUploadUrlView

    assert EvidenceUploadUrlView.serializer_class is None
    assert request_schemas(operation(EvidenceUploadUrlView)) == ((EvidenceUrlRequestSerializer,), None)


def test_missing_input_is_a_named_gap_without_suppressing_custom_getter_assertions():
    assert request_schemas(operation(NoDeclaredInput)) == ((), "no_schema")
    with pytest.raises(AssertionError, match="^custom getter is broken$"):
        request_schemas(operation(BrokenGetter))


def test_tree_probe_records_gaps_and_still_binds_every_declared_serializer(monkeypatch):
    missing, declared = operation(NoDeclaredInput), operation(HandlerInput)
    monkeypatch.setattr(probe, "operations", lambda: (missing, declared))
    properties = {}
    probe.test_every_d09_inventoried_serializer_binds_all_fields(properties.__setitem__)
    assert properties == {"tree_fix_1_schema_gaps": {missing.key: "no_schema"}}


@pytest.mark.parametrize("cls,message", [(BrokenInput, "lazy field construction is broken"),
                                        (BrokenGetter, "custom getter is broken")])
def test_tree_probe_preserves_exact_discovery_and_lazy_binding_failures(cls, message, monkeypatch):
    broken = operation(cls)
    monkeypatch.setattr(probe, "operations", lambda: (operation(HandlerInput), broken))
    with pytest.raises(AssertionError) as failure:
        probe.test_every_d09_inventoried_serializer_binds_all_fields(lambda *_args: None)
    assert broken.key in str(failure.value)
    assert message in str(failure.value)


def test_nested_read_only_serializer_failure_is_still_in_the_binding_probe():
    class Parent(s.Serializer):
        items = s.ListField(child=BrokenFields(read_only=True))
    failures = []
    probe.bind_fields(Parent(), "nested", failures)
    assert len(failures) == 1
    assert failures[0].startswith("nested.items[] (")
    assert "TypeError: lazy field construction is broken" in failures[0]

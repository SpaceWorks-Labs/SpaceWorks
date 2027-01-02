"""Round-5 regressions for discovery, fixture wiring and optional omission."""
from functools import wraps
from types import SimpleNamespace

import pytest
from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers as s
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from tests.census.adapters.d01_classification import assert_no_input, classify, request_reads
from tests.census.adapters.d01_nondrf import same_callback
from tests.census.adapters.d01_omission import assert_omission
from tests.census.adapters.d01_source import handler_serializers
from tests.census.adapters.serializer_factory_D06 import World
from tests.census.boundaries_census_D01 import boundaries
from tests.census.input_inventory_census_D09 import Operation

pytestmark = pytest.mark.area_api_contract


class Input(s.Serializer):
    title = s.CharField(max_length=8)


class Output(s.Serializer):
    identifier = s.IntegerField(read_only=True)


def operation(view, method="POST"):
    return Operation("/census-d01/", method, view.__module__ + "." + view.__qualname__,
                     view.as_view(), "d01-adapter-regression")


def validated_request(request, kind):
    body = kind(data=request.data)
    body.is_valid(raise_exception=True)
    return body.validated_data


def response_only(request, kind):
    return Response(kind({"identifier": 1}).data)


class HelperInput(APIView):
    serializer_class = Output

    @extend_schema(request=Input)
    def post(self, request):
        validated_request(request, Input)
        return response_only(request, Output)


class LocalImport(APIView):
    def post(self, request):
        from tests.census.test_adapters_census_D01 import Input as Body
        body = Body(data=request.data)
        body.is_valid(raise_exception=True)
        return Response(body.validated_data)


def constructed(view):
    """The class the handler's own import statement binds.

    tests/census has no __init__.py, so pytest imports this file under its
    basename while LocalImport's statement names the package path: two module
    objects, two Input classes. Discovery must return the one the code uses.
    """
    if view is LocalImport:
        import importlib
        return importlib.import_module("tests.census.test_adapters_census_D01").Input
    return Input


@pytest.mark.parametrize("view", [HelperInput, LocalImport])
def test_only_actual_input_constructors_enroll(view):
    expected = constructed(view)
    assert handler_serializers(operation(view)) == (expected,)
    contract = classify(operation(view))
    assert contract.kind == "input"
    assert contract.errors == ()
    assert {value for _name, value in contract.variants} == {expected}


class BodylessDestroy(generics.DestroyAPIView):
    serializer_class = Input  # Output on this method; it is not a DELETE body.


class DestroyWithBody(BodylessDestroy):
    def perform_destroy(self, instance):
        return self.request.data


class QuerysetWithBody(BodylessDestroy):
    def get_queryset(self):
        return self.request.data


def test_generic_delete_delegation_is_bodyless_but_input_drift_reopens_it():
    assert_no_input(classify(operation(BodylessDestroy, "DELETE")))
    changed = classify(operation(DestroyWithBody, "DELETE"))
    assert changed.kind == "input"
    with pytest.raises(AssertionError):
        assert_no_input(changed)
    assert classify(operation(QuerysetWithBody, "DELETE")).kind == "input"


class ImplicitBody(APIView):
    @extend_schema(request=None)
    def post(self, request):
        return Response(self.read_body())

    def read_body(self):
        return self.request.body


def test_implicit_self_request_helpers_cannot_be_declared_bodyless():
    assert request_reads(ImplicitBody.post, view_cls=ImplicitBody) == frozenset({"body"})
    contract = classify(operation(ImplicitBody))
    assert contract.kind == "input"
    assert contract.errors == (("request_schema", "no_schema"),)


class StrictEmpty(s.Serializer):
    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        if data:
            raise s.ValidationError({key: "Unexpected field." for key in data})
        return value


class StrictEmptyAction(APIView):
    @extend_schema(request=StrictEmpty)
    def post(self, request):
        body = StrictEmpty(data=request.data)
        body.is_valid(raise_exception=True)
        return Response(status=204)


class NonFieldEmpty(s.Serializer):
    def to_internal_value(self, data):
        if data:
            raise s.ValidationError({"non_field_errors": ["This action accepts no fields."]})
        return super().to_internal_value(data)


class NonFieldEmptyAction(APIView):
    @extend_schema(request=None)
    def post(self, request):
        NonFieldEmpty(data=request.data).is_valid(raise_exception=True)
        return Response(status=204)


def test_strict_empty_refusal_may_be_non_field_but_must_be_invalid():
    # Decision 494(2): (400, invalid) is the wire contract; the key is not decided.
    assert_no_input(classify(operation(NonFieldEmptyAction)))


class Populated(StrictEmpty):
    title = s.CharField(max_length=8)


def test_strict_empty_contract_is_asserted_and_new_fields_reopen_it():
    from tests.census.adapters.d01_classification import has_fields
    assert_no_input(classify(operation(StrictEmptyAction)))
    assert has_fields(Populated) is True


class HiddenMode(s.Serializer):
    def to_internal_value(self, data):
        if data.get("mode") == "approve":
            return super().to_internal_value(data)
        raise s.ValidationError({"code": "mode_required"})


def test_fieldless_mode_selection_keeps_its_semantic_input_obligation():
    from tests.census.adapters.d01_classification import has_fields
    assert has_fields(HiddenMode) is True


def test_two_many_annotations_cannot_share_peers_based_on_wrapper_class():
    from tests.census.adapters.d01_schema import same_schema
    assert same_schema(Input(many=True), Output(many=True)) is False


class Anchored(s.Serializer):
    title = s.CharField(max_length=8)
    anchors = s.DictField(child=s.CharField(max_length=500))


def test_collection_boundary_uses_dictionary_capable_shared_sampler():
    field = s.ListField(child=Anchored(), min_length=1, max_length=2)
    cases = {case.label: case for case in boundaries(field, world=World())}
    assert cases["max_length"].value == [{"title": "census", "anchors": {}}] * 2
    assert cases["max_length:outside"].code == "max_length"
    assert len(cases["max_length:outside"].value) == 3


class Window(s.Serializer):
    starts = s.IntegerField()
    ends = s.IntegerField()
    note = s.CharField(required=False, default="")

    def validate(self, attrs):
        if attrs["ends"] < attrs["starts"]:
            raise s.ValidationError("Reversed window.")
        return attrs


class Windows(s.Serializer):
    windows = Window(many=True)


def test_optional_omission_preserves_required_nested_peers_and_defaults():
    adapter = SimpleNamespace(body={"windows": [{"starts": 1, "ends": 2, "note": "desk"}]},
                              context={}, instance=None)
    assert_omission(Windows, ("windows", 0, "note"), adapter, ("windows", 0, "note"))
    assert adapter.body == {"windows": [{"starts": 1, "ends": 2, "note": "desk"}]}


class AdminOwner:
    def add(self, request):
        return request


def wrapper(method):
    @wraps(method)
    def callback(*args, **kwargs):
        return method(*args, **kwargs)
    return callback


def test_rebuilt_admin_wrappers_must_keep_the_same_registered_owner():
    owner = AdminOwner()
    assert same_callback(wrapper(owner.add), wrapper(owner.add)) is True
    assert same_callback(wrapper(owner.add), wrapper(AdminOwner().add)) is False


def test_shadowed_declarations_require_the_earlier_registered_resolver_callback():
    from django.test import override_settings
    from django.urls import path, resolve
    from tests.census.adapters.d01_nondrf import assert_binding

    first, second = wrapper(AdminOwner().add), wrapper(AdminOwner().add)
    urls = type("DuplicateURLs", (), {"urlpatterns": [path("census-d01/", first, name="add"),
                                                      path("census-d01/", second, name="add")]})
    item = Operation("/census-d01/", "POST", "shadowed.add", second, "add")
    with override_settings(ROOT_URLCONF=urls):
        match = resolve(item.path)
        assert match.func is first
        assert assert_binding(item, match) == "shadowed_by_earlier_identical_pattern"
        invented = Operation(item.path, item.method, item.view_key, wrapper(AdminOwner().add), item.name)
        with pytest.raises(AssertionError, match="callback must still be registered exactly once"):
            assert_binding(invented, match)


class BodyPermission(BasePermission):
    def has_object_permission(self, request, view, obj):
        return bool(request.data)


class ConfiguredBodyPermission(BodylessDestroy):
    permission_classes = [BodyPermission]


class OverriddenPermissions(BodylessDestroy):
    def get_permissions(self):  # DRF loops over THIS, not permission_classes.
        return [BodyPermission()]


def test_get_permissions_override_is_an_unresolved_forward_not_bodyless():
    # Review R1 finding 8: permission_classes resolve only through APIView's own get_permissions.
    get_object = generics.GenericAPIView.get_object
    assert "data" in request_reads(get_object, request_parameter=False, view_cls=ConfiguredBodyPermission)
    reads = request_reads(get_object, request_parameter=False, view_cls=OverriddenPermissions)
    assert "data" not in reads
    assert any(read.startswith("unresolved request forwarding: permission.has_object_permission") for read in reads)
    assert classify(operation(OverriddenPermissions, "DELETE")).kind == "input"

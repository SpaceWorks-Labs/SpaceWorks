"""Only fully proven scalar/non-state pipelines can earn generated reasons."""
from dataclasses import replace
from inspect import getsourcefile, getsourcelines

import pytest
from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, require_action
from apps.audit import services as audit
from apps.inventory.models import Category
from apps.makerspaces.guards import require_module
from tests.census.discovery_census_D10 import ReadRoute
from tests.census.generated_routes_census_D10 import non_state_reason, scalar_reason, write_inventory
from tests.census.generated_source_census_D10 import SourceGap
from tests.census.input_inventory_census_D09 import Operation

pytestmark = pytest.mark.area_api_contract


class Scalar(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)


class Detail(generics.RetrieveAPIView):
    serializer_class = Scalar

    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class Alias(Detail):
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


def route(cls):
    return ReadRoute("synthetic", "synthetic", "/synthetic/<int:pk>", cls.get, False, "GET", cls)


def test_argument_preserving_inherited_scalar_handlers_receive_independent_mount_reasons():
    first = route(Alias)
    second = replace(first, key="alias", template="/alias/<int:pk>")
    assert first.key != second.key
    assert "retrieves exactly one object" in scalar_reason(first)
    assert scalar_reason(first) == scalar_reason(second)


class ChangedRequest(Detail):
    def get(self, request, *args, **kwargs):
        return super().get(other_request, *args, **kwargs)


class ExtraEffect(Detail):
    def get(self, request, *args, **kwargs):
        self.observe()
        return super().get(request, *args, **kwargs)


class Collection(Detail):
    def get(self, request, *args, **kwargs):
        return []


@pytest.mark.parametrize("cls", [ChangedRequest, ExtraEffect, Collection])
def test_argument_changes_effects_and_custom_collections_remain_named_gaps(cls):
    with pytest.raises(SourceGap):
        scalar_reason(route(cls))


@pytest.mark.parametrize("attribute", ["get_serializer", "get_serializer_class", "retrieve", "dispatch", "finalize_response"])
def test_custom_pipeline_hooks_lose_the_scalar_reason(attribute):
    cls = type("Custom", (Detail,), {attribute: lambda self, *args, **kwargs: []})
    with pytest.raises(SourceGap):
        scalar_reason(route(cls))


def test_custom_serializer_initialization_cannot_hide_a_collection():
    class Changed(Scalar):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
    cls = type("CustomSchema", (Detail,), {"serializer_class": Changed})
    with pytest.raises(SourceGap, match="initialization"):
        scalar_reason(route(cls))


def owning(function):
    function.__module__ = "apps.census_source_fixture_d10"
    return function


class Input(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ("id", "name", "slug", "display_order")
        read_only_fields = ("id",)


class Create(generics.CreateAPIView):
    serializer_class = Input
    permission_classes = [IsActiveStaff]

    @extend_schema(request=Input, responses={201: Input})
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)

    @owning
    def perform_create(self, serializer):
        require_module(self.kwargs["makerspace_id"], "public_inventory")
        require_action(self.request.user, rbac.Action.EDIT_INVENTORY, self.kwargs["makerspace_id"])
        row = serializer.save(makerspace_id=self.kwargs["makerspace_id"])
        audit.record(self.request.user, "category.created", makerspace=row.makerspace, target=row)


def operation(cls):
    return Operation("/generated/<int:makerspace_id>/", "POST", cls.__module__ + "." + cls.__name__,
                     cls.as_view(), "generated")


def test_plain_model_projection_can_prove_a_write_has_no_lifecycle_command():
    reason = non_state_reason(operation(Create))
    assert "inventory.Category" in reason
    assert "no state-machine command" in reason


def opaque_callback():
    return None


class Opaque(Create):
    @owning
    def perform_create(self, serializer):
        require_module(self.kwargs["makerspace_id"], "public_inventory")
        require_action(self.request.user, rbac.Action.EDIT_INVENTORY, self.kwargs["makerspace_id"])
        opaque_callback()
        row = serializer.save(makerspace_id=self.kwargs["makerspace_id"])
        audit.record(self.request.user, "category.created", makerspace=row.makerspace, target=row)


def test_an_opaque_call_cannot_gain_a_non_state_reason_from_the_plain_model_alone():
    with pytest.raises(SourceGap, match="opaque resolved call"):
        non_state_reason(operation(Opaque))


from django.core.validators import EmailValidator

email_validator = EmailValidator()


class WithCallable(Create):
    @owning
    def perform_create(self, serializer):
        # 1290 sweep: declare the same RBAC action as the base fixture; backend/apps/admin_api/permissions.py:50
        require_module(self.kwargs["makerspace_id"], "public_inventory")
        require_action(self.request.user, rbac.Action.EDIT_INVENTORY, self.kwargs["makerspace_id"])
        email_validator("staff@example.test")
        row = serializer.save(makerspace_id=self.kwargs["makerspace_id"])
        audit.record(self.request.user, "category.created", makerspace=row.makerspace, target=row)


# 1290 sweep: assert the opaque-call gap at the validator call after RBAC compilation; backend/tests/census/generated_routes_census_D10.py:164
def test_unhashable_validator_retains_its_named_gap_and_cannot_abort_the_route_inventory(monkeypatch):
    from tests.census import discovery_census_D10, input_inventory_census_D09

    operations = (operation(WithCallable), operation(Create))
    routes = tuple(ReadRoute(op.key, op.name, op.path, cls.post, False, op.method, cls)
                   for op, cls in zip(operations, (WithCallable, Create), strict=True))
    monkeypatch.setattr(discovery_census_D10, "http_routes", lambda: routes)
    monkeypatch.setattr(input_inventory_census_D09, "operations", lambda: operations)

    handler = WithCallable.perform_create
    lines, start = getsourcelines(handler)
    validator_line = next(number for number, line in enumerate(lines, start)
                          if line.strip() == 'email_validator("staff@example.test")')
    reasons, gaps = write_inventory.__wrapped__()
    assert gaps == {operations[0].key: f"{getsourcefile(handler)}:{validator_line}: "
                                     "opaque resolved call needs its no-lifecycle effect proof"}
    assert reasons.keys() == {operations[1].key}


def test_unrelated_compiler_type_errors_remain_failures(monkeypatch):
    from tests.census import generated_contracts_census_D11 as compiler
    def broken(_operation):
        raise TypeError("a different compiler defect")
    monkeypatch.setattr(compiler, "compile_plan", broken)
    with pytest.raises(TypeError, match="different compiler defect"):
        non_state_reason(operation(Create))

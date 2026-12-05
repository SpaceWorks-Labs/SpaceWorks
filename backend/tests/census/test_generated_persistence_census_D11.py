"""Source certificates for new families must reject transformed/ambiguous writes."""
from types import SimpleNamespace

import pytest
from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, require_action
from apps.audit import services as audit
from apps.inventory.models import Category
from apps.makerspaces.guards import require_module
from apps.makerspaces.models import Makerspace
from apps.operations.models_stocktake_discipline import StocktakePolicy
from tests.census.generated_contracts_census_D11 import compile_plan
from tests.census.generated_mutations_census_D11 import deletion_subject
from tests.census.generated_proofs_census_D11 import assert_effect, refusal_field
from tests.census.generated_source_census_D11 import SourceGap
from tests.census.adapters.d09_crud import field_codes
from tests.census.input_inventory_census_D09 import Operation
from tests.census.test_generated_source_census_D11 import Input, owning
from tests.census.completion_worlds_census_D11 import completion_seed, completion_world  # noqa: F401
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.events.conftest import event_test_host  # noqa: F401

pytestmark = pytest.mark.area_audit


class DTO(serializers.Serializer):
    name = serializers.CharField()
    slug = serializers.SlugField()


class ORMCreate(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(request=DTO, responses={201: Input})
    @owning
    def post(self, request, makerspace_id):
        require_module(makerspace_id, "public_inventory")
        require_action(request.user, rbac.Action.EDIT_INVENTORY, makerspace_id)
        payload = DTO(data=request.data)
        payload.is_valid(raise_exception=True)
        row = Category.objects.create(makerspace_id=makerspace_id, **payload.validated_data)
        audit.record(request.user, "category.created", makerspace=row.makerspace, target=row)
        return Response(Input(row).data, status=201)


def operation(cls, method="POST"):
    return Operation("/generated/<int:makerspace_id>/<int:pk>/", method,
                     cls.__module__ + "." + cls.__name__, cls.as_view(), "generated")


def test_orm_create_derives_dto_model_and_exact_untransformed_projection():
    plan = compile_plan(operation(ORMCreate))
    assert (plan.family, plan.schema, plan.model, plan.status, plan.action) == (
        "model_create", DTO, Category, 201, "category.created")
    assert plan.mutation.node.func.attr == "create"
    assert plan.target == "row" and plan.singleton is None
    assert plan.actions == (rbac.Action.EDIT_INVENTORY,)
    assert plan.gates == ("public_inventory",)


class TransformedCreate(ORMCreate):
    @extend_schema(request=DTO, responses={201: Input})
    @owning
    def post(self, request, makerspace_id):
        require_module(makerspace_id, "public_inventory")
        require_action(request.user, rbac.Action.EDIT_INVENTORY, makerspace_id)
        payload = DTO(data=request.data)
        payload.is_valid(raise_exception=True)
        row = Category.objects.create(makerspace_id=makerspace_id, **dict(payload.validated_data))
        audit.record(request.user, "category.created", makerspace=row.makerspace, target=row)
        return Response(Input(row).data, status=201)


def test_transformed_mapping_remains_a_named_source_gap():
    with pytest.raises(SourceGap, match="untransformed serializer.validated_data"):
        compile_plan(operation(TransformedCreate))


class Destroy(generics.DestroyAPIView):
    serializer_class = Input
    permission_classes = [IsActiveStaff]

    @extend_schema(request=None, responses={204: None})
    def delete(self, request, *args, **kwargs):
        return super().delete(request, *args, **kwargs)

    @owning
    def get_queryset(self):
        require_module(self.kwargs["makerspace_id"], "public_inventory")
        require_action(self.request.user, rbac.Action.EDIT_INVENTORY, self.kwargs["makerspace_id"])
        return rbac.scope_by_action(self.request.user, rbac.Action.EDIT_INVENTORY, Category.objects.all())

    @owning
    def perform_destroy(self, instance):
        audit.record(self.request.user, "category.deleted", makerspace=instance.makerspace, target=instance)
        instance.delete()


class CustomLookup(Destroy):
    @owning
    def get_object(self):
        return super().get_object()


def test_destroy_requires_standard_lookup_and_preserves_exact_siblings():
    plan = compile_plan(operation(Destroy, "DELETE"))
    assert (plan.family, plan.status, plan.action, plan.target) == ("model_destroy", 204, "category.deleted", "instance")
    case = SimpleNamespace(target=SimpleNamespace(pk=7), expected={})
    before = {7: {"id": 7, "name": "Target"}, 8: {"id": 8, "name": "Sibling"}}
    assert assert_effect(plan, case, before, {8: before[8]}, None, None) == 7
    with pytest.raises(AssertionError):
        assert_effect(plan, case, before, {}, None, None)
    with pytest.raises(SourceGap, match="standard DRF get_object"):
        compile_plan(operation(CustomLookup, "DELETE"))


class PolicyInput(serializers.ModelSerializer):
    class Meta:
        model = StocktakePolicy
        fields = ("blind_default", "variance_threshold")


class Singleton(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(request=PolicyInput, responses={200: PolicyInput})
    @owning
    def put(self, request, makerspace_id):
        require_module(makerspace_id, "stocktake")
        require_action(request.user, rbac.Action.MANAGE_MAKERSPACE, makerspace_id)
        space = rbac.scope_by_action(request.user, rbac.Action.MANAGE_MAKERSPACE,
                                    Makerspace.objects.all(), field="id").get(pk=makerspace_id)
        row, _created = StocktakePolicy.objects.get_or_create(makerspace=space)
        payload = PolicyInput(row, data=request.data)
        payload.is_valid(raise_exception=True)
        payload.save()
        audit.record(request.user, "stocktake.policy_updated", makerspace=row.makerspace, target=row)
        return Response(payload.data)


def test_existing_tenant_singleton_derives_lookup_and_save_as_one_effect():
    plan = compile_plan(operation(Singleton, "PUT"))
    assert (plan.family, plan.model, plan.status, plan.action) == (
        "model_singleton_update", StocktakePolicy, 200, "stocktake.policy_updated")
    assert plan.singleton.node.func.attr == "get_or_create"
    assert plan.mutation.node.func.attr == "save"
    assert plan.target == "row"


class NonUniqueSingleton(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(request=Input, responses={200: Input})
    @owning
    def put(self, request, makerspace_id):
        require_module(makerspace_id, "public_inventory")
        require_action(request.user, rbac.Action.EDIT_INVENTORY, makerspace_id)
        space = rbac.scope_by_action(request.user, rbac.Action.EDIT_INVENTORY,
                                    Makerspace.objects.all(), field="id").get(pk=makerspace_id)
        row, _created = Category.objects.get_or_create(makerspace=space)
        payload = Input(row, data=request.data)
        payload.is_valid(raise_exception=True)
        payload.save()
        audit.record(request.user, "category.updated", makerspace=space, target=row)
        return Response(payload.data)


def test_a_many_row_tenant_relation_cannot_be_certified_as_a_singleton():
    with pytest.raises(SourceGap, match="database-unique makerspace relation"):
        compile_plan(operation(NonUniqueSingleton, "PUT"))


@pytest.mark.django_db(transaction=True)
def test_delete_with_a_real_set_null_child_remains_an_exact_effect_gap(completion_world):
    category, product = completion_world.objects["category"], completion_world.objects["product"]
    product.category = category
    product.save(update_fields=["category"])
    with pytest.raises(SourceGap, match="delete has cascades/field updates/private effects"):
        deletion_subject(SimpleNamespace(model=Category), SimpleNamespace(target=category))
    category.refresh_from_db()
    product.refresh_from_db()
    assert product.category_id == category.pk


def test_text_only_poison_has_exact_invalid_code_without_admitting_custom_decoders():
    assert refusal_field(DTO()) == ("name", "invalid")
    decoded = DTO(data={"name": {}, "slug": "valid-slug"})
    assert decoded.is_valid() is False
    assert field_codes(decoded.errors) == {"name": ["invalid"]}
    class Custom(serializers.CharField):
        def run_validation(self, data=serializers.empty):
            return super().run_validation(data)
    class Opaque(serializers.Serializer):
        name = Custom()
    with pytest.raises(SourceGap, match="no primitive field"):
        refusal_field(Opaque())

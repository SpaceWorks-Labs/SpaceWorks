"""Direct APIViews need the same exact instance and missing-object guarantees."""
import ast

import pytest
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, require_action
from apps.audit import services as audit
from apps.inventory.models import Category
from apps.makerspaces.guards import require_module
from tests.census.generated_contracts_census_D11 import compile_plan
from tests.census.generated_source_census_D11 import SourceGap
from tests.census.input_inventory_census_D09 import Operation
from tests.census.test_generated_source_census_D11 import Input, owning

pytestmark = pytest.mark.area_audit


def operation(cls, method):
    return Operation("/generated/<int:makerspace_id>/<int:pk>/", method,
                     cls.__module__ + "." + cls.__name__, cls.as_view(), "generated")


class DirectDelete(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(request=None, responses={204: None})
    @owning
    def delete(self, request, makerspace_id, pk):
        require_module(makerspace_id, "public_inventory")
        require_action(request.user, rbac.Action.EDIT_INVENTORY, makerspace_id)
        row = get_object_or_404(rbac.scope_by_action(
            request.user, rbac.Action.EDIT_INVENTORY, Category.objects.filter(makerspace_id=makerspace_id)), pk=pk)
        audit.record(request.user, "category.deleted", makerspace=row.makerspace, target=row)
        row.delete()
        return Response(status=204)


def test_bodyless_direct_delete_derives_model_lookup_status_action_and_gates():
    plan = compile_plan(operation(DirectDelete, "DELETE"))
    assert (plan.family, plan.model, plan.status, plan.action, plan.target) == (
        "model_destroy", Category, 204, "category.deleted", "row")
    assert plan.actions == (rbac.Action.EDIT_INVENTORY,)
    assert plan.gates == ("public_inventory",)
    assert plan.schema().fields == {}
    assert plan.constructor is None and plan.singleton is None


class TransformedPK(DirectDelete):
    @extend_schema(request=None, responses={204: None})
    @owning
    def delete(self, request, makerspace_id, pk):
        require_module(makerspace_id, "public_inventory")
        require_action(request.user, rbac.Action.EDIT_INVENTORY, makerspace_id)
        row = get_object_or_404(rbac.scope_by_action(
            request.user, rbac.Action.EDIT_INVENTORY, Category.objects.all()), pk=pk + 1)
        audit.record(request.user, "category.deleted", makerspace=row.makerspace, target=row)
        row.delete()
        return Response(status=204)


class BodyfulDelete(DirectDelete):
    @extend_schema(request=Input, responses={204: None})
    def delete(self, request, makerspace_id, pk):
        return super().delete(request, makerspace_id, pk)


@pytest.mark.parametrize("cls,fact", [(TransformedPK, "untransformed pk lookup"),
                                      (BodyfulDelete, "bodyless OpenAPI request")])
def test_delete_cannot_borrow_a_missing_pk_or_bodyless_contract(cls, fact):
    with pytest.raises(SourceGap, match=fact):
        compile_plan(operation(cls, "DELETE"))


class DirectUpdate(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(request=Input, responses={200: Input})
    @owning
    def patch(self, request, makerspace_id, pk):
        require_module(makerspace_id, "public_inventory")
        require_action(request.user, rbac.Action.EDIT_INVENTORY, makerspace_id)
        row = get_object_or_404(rbac.scope_by_action(
            request.user, rbac.Action.EDIT_INVENTORY, Category.objects.filter(makerspace_id=makerspace_id)), pk=pk)
        payload = Input(row, data=request.data, partial=True)
        payload.is_valid(raise_exception=True)
        payload.save()
        audit.record(request.user, "category.updated", makerspace=row.makerspace, target=row)
        return Response(payload.data)


class KeywordInstance(DirectUpdate):
    @extend_schema(request=Input, responses={200: Input})
    @owning
    def patch(self, request, makerspace_id, pk):
        require_module(makerspace_id, "public_inventory")
        require_action(request.user, rbac.Action.EDIT_INVENTORY, makerspace_id)
        row = get_object_or_404(rbac.scope_by_action(
            request.user, rbac.Action.EDIT_INVENTORY, Category.objects.filter(makerspace_id=makerspace_id)), pk=pk)
        payload = Input(instance=row, data=request.data, partial=True)
        payload.is_valid(raise_exception=True)
        row = payload.save()
        audit.record(request.user, "category.updated", makerspace=row.makerspace, target=row)
        return Response(payload.data)


@pytest.mark.parametrize("cls", [DirectUpdate, KeywordInstance])
def test_direct_update_binds_the_saved_instance_with_or_without_assignment(cls):
    plan = compile_plan(operation(cls, "PATCH"))
    assert (plan.family, plan.schema, plan.model, plan.status, plan.action, plan.target, plan.partial) == (
        "model_update", Input, Category, 200, "category.updated", "row", True)
    assert plan.actions == (rbac.Action.EDIT_INVENTORY,)
    assert plan.gates == ("public_inventory",)
    assert ast.unparse(plan.mutation.node.func) == "payload.save"
    assert plan.constructor is not None and plan.singleton is None


class MissingInstance(DirectUpdate):
    @extend_schema(request=Input, responses={200: Input})
    @owning
    def patch(self, request, makerspace_id, pk):
        require_module(makerspace_id, "public_inventory")
        require_action(request.user, rbac.Action.EDIT_INVENTORY, makerspace_id)
        row = get_object_or_404(rbac.scope_by_action(
            request.user, rbac.Action.EDIT_INVENTORY, Category.objects.all()), pk=pk)
        payload = Input(data=request.data, partial=True)
        payload.is_valid(raise_exception=True)
        payload.save()
        audit.record(request.user, "category.updated", makerspace=row.makerspace, target=row)
        return Response(payload.data)


def test_patch_without_an_instance_cannot_be_certified_as_an_update():
    with pytest.raises(SourceGap, match="exact audited instance"):
        compile_plan(operation(MissingInstance, "PATCH"))


class ReboundInstance(DirectUpdate):
    @extend_schema(request=Input, responses={200: Input})
    @owning
    def patch(self, request, makerspace_id, pk):
        require_module(makerspace_id, "public_inventory")
        require_action(request.user, rbac.Action.EDIT_INVENTORY, makerspace_id)
        row = get_object_or_404(rbac.scope_by_action(
            request.user, rbac.Action.EDIT_INVENTORY, Category.objects.all()), pk=pk)
        payload = Input(row, data=request.data, partial=True)
        payload.is_valid(raise_exception=True)
        row = Category()
        payload.save()
        audit.record(request.user, "category.updated", makerspace=row.makerspace, target=row)
        return Response(payload.data)


def test_rebinding_the_audit_target_cannot_hide_the_instance_that_was_saved():
    with pytest.raises(SourceGap, match="rebound after instance binding"):
        compile_plan(operation(ReboundInstance, "PATCH"))

"""Reject false source certificates before they can join the mounted census."""
import ast
from types import SimpleNamespace

import pytest
from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, require_action
from apps.audit import services as audit
from apps.inventory.models import Category
from apps.makerspaces.guards import require_module
from tests.census.generated_contracts_census_D11 import compile_plan
from tests.census.generated_proofs_census_D11 import refusal_field, stored_values
from tests.census.generated_source_census_D11 import SourceGap, graph, sites, unconditional
from tests.census.input_inventory_census_D09 import Operation

pytestmark = pytest.mark.area_audit


def owning(function):
    # Test-only source owners participate in the same graph as app functions.
    # No product implementation, permission, model or serializer is replaced.
    function.__module__ = "apps.census_source_fixture"
    return function


class Input(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ("id", "name", "slug", "display_order")
        read_only_fields = ("id",)


class StandardCreate(generics.CreateAPIView):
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


def operation(cls, *, path="/generated/<int:makerspace_id>/", name="generated", callback=None):
    return Operation(path, "POST", cls.__module__ + "." + cls.__name__, callback or cls.as_view(), name)


def test_standard_pipeline_derives_schema_status_action_gate_model_and_target():
    plan = compile_plan(operation(StandardCreate))
    assert (plan.schema, plan.model, plan.status, plan.action, plan.target, plan.partial) == (
        Input, Category, 201, "category.created", "row", False)
    assert plan.actions == (rbac.Action.EDIT_INVENTORY,)
    assert plan.gates == ("public_inventory",)
    assert plan.family == "model_create"


def test_alias_mounts_receive_separate_contracts_without_a_route_allowlist():
    callback = StandardCreate.as_view()
    first = operation(StandardCreate, callback=callback)
    alias = operation(StandardCreate, callback=callback, path="/alias/<int:makerspace_id>/", name="alias")
    from tests.census.completion_contracts_census_D11 import identity
    assert identity(first) != identity(alias)
    assert compile_plan(first) == compile_plan(alias)


class ConditionalAudit(StandardCreate):
    @owning
    def perform_create(self, serializer):
        require_module(self.kwargs["makerspace_id"], "public_inventory")
        require_action(self.request.user, rbac.Action.EDIT_INVENTORY, self.kwargs["makerspace_id"])
        row = serializer.save(makerspace_id=self.kwargs["makerspace_id"])
        if row.name:
            audit.record(self.request.user, "category.created", makerspace=row.makerspace, target=row)


class EarlyReturn(StandardCreate):
    @owning
    def perform_create(self, serializer):
        require_module(self.kwargs["makerspace_id"], "public_inventory")
        require_action(self.request.user, rbac.Action.EDIT_INVENTORY, self.kwargs["makerspace_id"])
        if serializer.validated_data["name"]:
            return
        row = serializer.save(makerspace_id=self.kwargs["makerspace_id"])
        audit.record(self.request.user, "category.created", makerspace=row.makerspace, target=row)


class ExtraWrite(StandardCreate):
    @owning
    def perform_create(self, serializer):
        require_module(self.kwargs["makerspace_id"], "public_inventory")
        require_action(self.request.user, rbac.Action.EDIT_INVENTORY, self.kwargs["makerspace_id"])
        row = serializer.save(makerspace_id=self.kwargs["makerspace_id"])
        row.name = "unaccounted"
        audit.record(self.request.user, "category.created", makerspace=row.makerspace, target=row)


@pytest.mark.parametrize("cls,fact", [
    (ConditionalAudit, "conditional audit"),
    (EarlyReturn, "conditional return"),
    (ExtraWrite, "explicit attribute writes"),
])
def test_source_changes_lose_the_certificate_until_the_missing_fact_is_proven(cls, fact):
    with pytest.raises(SourceGap, match=fact):
        compile_plan(operation(cls))


@owning
def emit(actor, row):
    audit.record(actor, "category.created", makerspace=row.makerspace, target=row)


@owning
def twice(actor, row):
    emit(actor, row)
    emit(actor, row)


@owning
def conditional_helper(actor, row):
    if row.name:
        emit(actor, row)


def test_helper_invocations_preserve_multiplicity_and_conditional_execution():
    twice_calls = graph((twice,), StandardCreate)
    assert len([site for site, target, _local in twice_calls if target is audit.record]) == 2
    conditional_calls = graph((conditional_helper,), StandardCreate)
    sites_of_audit = [site for site, target, _local in conditional_calls if target is audit.record]
    assert len(sites_of_audit) == 1
    assert unconditional(sites_of_audit[0]) is False


def test_primitive_poison_oracle_does_not_accept_an_opaque_document_decoder():
    class Opaque(serializers.Serializer):
        body = serializers.JSONField()
    with pytest.raises(SourceGap, match="no primitive field"):
        refusal_field(Opaque())
    # CharField overrides run_validation for blank handling; display_order is
    # the first field whose entire primitive decoder matches this proof.
    assert refusal_field(Input()) == ("display_order", "invalid")


def test_field_projection_preserves_foreign_key_identity_and_null():
    plan = SimpleNamespace(model=Category)
    space = SimpleNamespace(pk=41)
    assert stored_values(plan, {"makerspace": space, "name": "Kept"}) == {"makerspace_id": 41, "name": "Kept"}
    assert stored_values(plan, {"makerspace_id": 41}) == {"makerspace_id": 41}
    assert stored_values(plan, {"makerspace": None}) == {"makerspace_id": None}


def test_decorators_are_not_counted_as_executed_persistence_or_audit():
    assert not any(isinstance(site.node, ast.Call) and isinstance(site.node.func, ast.Name)
                   and site.node.func.id == "extend_schema" for site in sites(StandardCreate.post))


def test_patch_projection_preserves_omitted_defaults_after_complete_validation():
    from tests.census.generated_preparation_census_D11 import mutation_input
    class Defaults(serializers.Serializer):
        name = serializers.CharField()
        icon = serializers.CharField(default="replacement")
    body = {"name": "Changed"}
    complete = Defaults(data=body, partial=False)
    complete.is_valid(raise_exception=True)
    assert complete.validated_data == {"name": "Changed", "icon": "replacement"}
    plan = SimpleNamespace(schema=Defaults, partial=True)
    actual = mutation_input(plan, body, SimpleNamespace(icon="Retained"), {})
    assert actual.validated_data == {"name": "Changed"}


def test_source_values_preserve_url_scope_and_refuse_unproved_calls():
    from tests.census.generated_source_census_D11 import keyword
    from tests.census.generated_values_census_D11 import source_value
    plan = compile_plan(operation(StandardCreate))
    actor, space = SimpleNamespace(pk=8), SimpleNamespace(pk=41)
    context = {"view": SimpleNamespace(kwargs={"makerspace_id": 41}), "request": SimpleNamespace(user=actor)}
    world = SimpleNamespace(actor=actor, space=space)
    assert source_value(plan, plan.mutation, keyword(plan.mutation, "makerspace_id"), world, context) == 41
    with pytest.raises(SourceGap, match="no proven constant"):
        source_value(plan, plan.mutation, ast.parse("unproved_call()", mode="eval").body, world, context)


def opaque_module_helper():
    pass


opaque_module_helper.__module__ = None


@owning
def calls_opaque_module():
    opaque_module_helper()


def test_unknown_module_metadata_retains_the_call_without_crashing_source_discovery():
    calls = graph((calls_opaque_module,), StandardCreate)
    assert len(calls) == 1
    assert calls[0][1] is opaque_module_helper
    assert not any(target is audit.record for _site, target, _local in calls)

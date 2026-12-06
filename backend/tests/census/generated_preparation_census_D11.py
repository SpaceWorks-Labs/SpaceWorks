"""Construct one fully validated witness using D07 bindings and D09 families."""
from types import SimpleNamespace

from django.db import models
from django.urls import resolve

from tests.census.adapters.d07_models import child_bindings, local_row
from tests.census.adapters.d09_construction import validated
from tests.census.adapters.d09_factory import FactoryOperation, PARAMETER, mounted_path
from tests.census.adapters.d09_schema import schema_view
from tests.census.adapters.d10_factory import PreparedRequest
from tests.census.generated_source_census_D11 import SourceGap, keyword
from tests.census.generated_values_census_D11 import source_value
from tests.census.input_inventory_census_D09 import instantiate


def mutation_input(plan, body, target, context):
    """Full construction and the endpoint's PATCH omission semantics are distinct."""
    actual = instantiate(plan.schema, data=body, instance=target, context=context, partial=plan.partial)
    actual.is_valid(raise_exception=True)
    return actual


def extras(plan, world, checked):
    """Prove save kwargs from constants, controller context and typed scope rows."""
    site = plan.mutation
    result = {}
    for item in site.node.keywords:
        if item.arg is None:
            if site.node.func.attr == "create":
                continue  # persistence() proved the sole validated_data expansion.
            site.missing("expanded save kwargs need an exact persisted field projection")
        result[item.arg] = source_value(plan, site, item.value, world, checked.context, checked.instance)
    return result


def prepare(operation, plan, world, transport):
    adapted = FactoryOperation(operation.path, operation.method, operation.callback.cls, operation.callback,
                               operation.name, operation.name.rsplit(":", 1)[-1], operation.key)
    target = None if plan.family == "model_create" else local_row(plan.model, world)
    bindings = {} if target is None else {"pk": target.pk}
    bindings = child_bindings(adapted, world, bindings)
    path = mounted_path(operation, world, bindings=bindings)
    match = resolve(path)
    assert (match.view_name, match.func) == (operation.name, operation.callback)
    view, _inspector = schema_view(operation, actor=world.actor, kwargs=match.kwargs)
    view.swagger_fake_view = False
    getter = getattr(view, "get_serializer_context", None)
    context = getter() if callable(getter) else {"request": view.request, "view": view, "format": None}
    if plan.constructor is not None and keyword(plan.constructor, "context") is not None:
        supplied = source_value(plan, plan.constructor, keyword(plan.constructor, "context"), world, context, target)
        context = {**context, **supplied}
    owner = SimpleNamespace(space=world.space, actor=world.actor, objects=world.objects,
                            client=world.clients[transport])
    if plan.singleton is not None:
        scope = source_value(plan, plan.singleton, keyword(plan.singleton, "makerspace"), world, context, target)
        if scope.pk != world.space.pk or target.makerspace_id != scope.pk:
            raise SourceGap(f"{operation.key}: singleton fixture does not match its proven tenant lookup")
    if plan.family == "model_destroy":
        from tests.census.generated_mutations_census_D11 import deletion_subject
        integers = {"AutoField", "BigAutoField", "SmallAutoField", "IntegerField", "BigIntegerField"}
        if plan.model._meta.pk.get_internal_type() not in integers or ("int", "pk") not in PARAMETER.findall(operation.path):
            raise SourceGap(f"{operation.key}: missing-object refusal needs an integer pk URL and model binding")
        absent = (plan.model._base_manager.aggregate(last=models.Max("pk"))["last"] or 0) + 1
        assert not plan.model._base_manager.filter(pk=absent).exists()
        refused = mounted_path(operation, world, bindings={**bindings, "pk": absent})
        case = SimpleNamespace(prepared=PreparedRequest(owner, operation.method, path, None, None),
                               target=target, expected={}, refusal_url=refused)
        deletion_subject(plan, case)
        return case
    options = {"instance": target, "context": context, "partial": False}
    body, checked = validated(plan.schema, world, options, None, operation)
    assert checked.partial is False and checked.is_valid() is True

    def projection(wire):
        actual = mutation_input(plan, wire, target, context)
        extra = extras(plan, world, actual)
        if plan.mutation.node.func.attr == "create" and set(actual.validated_data) & set(extra):
            raise SourceGap(f"{operation.key}: ORM kwargs collide with validated input; needs an omission/projection witness")
        return {**actual.validated_data, **extra}

    expected = projection(body)
    if target is not None and all(getattr(target, key) == value for key, value in expected.items()):
        # Add declared optional fields, never alter a state/quantity to make the
        # fixture pass. Every candidate still goes through full object validation.
        from tests.census.adapters.d09_construction import bodies
        for candidate in bodies(instantiate(plan.schema, **options), world, optional=True):
            attempt = instantiate(plan.schema, data=candidate, **options)
            if attempt.is_valid() and any(getattr(target, key) != val for key, val in attempt.validated_data.items()):
                body, checked = candidate, attempt
                expected = projection(body)
                break
        else:
            raise SourceGap(f"{operation.key}: declaration-derived update witness changes no persisted field")
    if "makerspace" in {field.name for field in plan.model._meta.concrete_fields}:
        if target is None and "makerspace" not in expected and "makerspace_id" not in expected:
            raise SourceGap(f"{operation.key}: creation has no proven tenant binding")
        if target is not None and target.makerspace_id != world.space.pk:
            raise SourceGap(f"{operation.key}: constructed target is outside the fixture tenant")
    return SimpleNamespace(prepared=PreparedRequest(owner, operation.method, path, body, checked),
                           target=target, expected=expected)

"""Fresh declared input for each committed probe, including valid no-op PATCHes."""
from types import SimpleNamespace
from uuid import uuid4

from django.urls import resolve
from rest_framework import serializers as s
from rest_framework.exceptions import APIException
from rest_framework.validators import UniqueValidator

from tests.census.adapters.d07_models import child_bindings, local_row
from tests.census.adapters.d09_construction import validated
from tests.census.adapters.d09_factory import FactoryOperation, mounted_path
from tests.census.adapters.d09_schema import schema_view
from tests.census.adapters.d10_factory import PreparedRequest
from tests.census.generated_preparation_census_D11 import extras, mutation_input
from tests.census.generated_source_census_D11 import SourceGap, keyword
from tests.census.generated_values_census_D11 import source_value
from tests.census.input_inventory_census_D09 import instantiate


def prepare(operation, hostile, world, transport):
    plan = hostile.persistence
    target = None if plan.family == "model_create" else local_row(plan.model, world)
    if target is not None:
        target.refresh_from_db()
    adapted = FactoryOperation(operation.path, operation.method, operation.callback.cls,
        operation.callback, operation.name, operation.name.rsplit(":", 1)[-1], operation.key)
    bindings = child_bindings(adapted, world, {} if target is None else {"pk": target.pk})
    path = mounted_path(operation, world, bindings=bindings)
    view, _inspector = schema_view(operation, actor=world.actor, kwargs=resolve(path).kwargs)
    view.swagger_fake_view = False
    getter = getattr(view, "get_serializer_context", None)
    context = getter() if callable(getter) else {"request": view.request, "view": view, "format": None}
    if plan.constructor is not None and keyword(plan.constructor, "context") is not None:
        context = {**context, **source_value(plan, plan.constructor, keyword(plan.constructor, "context"),
                                           world, context, target)}
    options = {"instance": target, "context": context, "partial": False}
    # Accepted corpus writes commit. Fresh declared uniqueness witnesses prevent
    # one successful create from invalidating the next probe's unrelated fields.
    values = {}
    root = instantiate(plan.schema, **options)
    unique_sets = [*plan.model._meta.unique_together,
                   *(rule.fields for rule in plan.model._meta.constraints if getattr(rule, "fields", ()))]
    for name, field in root.fields.items():
        if field.read_only or type(field) not in {s.CharField, s.SlugField}:
            continue
        column = plan.model._meta.get_field(name)
        if not (column.unique or any(name in names for names in unique_sets)
                or any(isinstance(rule, UniqueValidator) for rule in field.validators)):
            continue
        candidate = ("d09-" + uuid4().hex)[:field.max_length] if field.max_length else "d09-" + uuid4().hex
        try:
            field.run_validation(candidate)
        except APIException:
            continue  # Real restricted vocabularies still need their domain facts.
        values[name] = candidate
    body, checked = validated(plan.schema, world, options, values, operation)
    assert checked.partial is False and checked.is_valid() is True
    owner = SimpleNamespace(space=world.space, actor=world.actor, objects=world.objects,
                            client=world.clients[transport])
    actual = mutation_input(plan, body, target, context)
    extra = extras(plan, world, actual)
    if plan.mutation.node.func.attr == "create" and actual.validated_data.keys() & extra.keys():
        raise SourceGap(f"{operation.key}: ORM kwargs collide with the validated input")
    expected = {**actual.validated_data, **extra}
    tenant = next((field for field in plan.model._meta.concrete_fields if field.name == "makerspace"), None)
    if tenant is not None:
        scope = expected.get("makerspace", expected.get("makerspace_id", getattr(target, "makerspace_id", None)))
        if getattr(scope, "pk", scope) != world.space.pk:
            raise SourceGap(f"{operation.key}: exact persisted tenant binding missing")
    if plan.singleton is not None:
        scope = source_value(plan, plan.singleton, keyword(plan.singleton, "makerspace"), world, context, target)
        if target.makerspace_id != scope.pk or scope.pk != world.space.pk:
            raise SourceGap(f"{operation.key}: existing singleton does not match the tenant lookup")
    return SimpleNamespace(prepared=PreparedRequest(owner, operation.method, path, body, checked),
                           target=target, expected=expected)

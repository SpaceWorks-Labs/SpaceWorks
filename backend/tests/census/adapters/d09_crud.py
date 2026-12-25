"""A complete HTTP family for the category aggregate, discovered by model schema.

The runner is scalar-CRUD machinery. Category's slug/name rule is its one domain
peer: always provide a distinct valid slug while poisoning another field. New
fields or different write handlers fail the contract rather than being omitted.
"""
import ast
import inspect
import json
import textwrap
from copy import deepcopy
from functools import lru_cache
from uuid import uuid4

from django.core.cache import cache
from django.db import connection
from django.urls import resolve
from rest_framework import mixins, serializers as s

from apps.audit.models import AuditLog
from apps.inventory.models import Category, InventoryProduct
from tests.census.adapters.d07_inputs import sample
from tests.census.adapters.d09_factory import prepare_operation
from tests.census.input_inventory_census_D09 import instantiate, operations, request_schemas

SCALARS = {s.CharField, s.SlugField, s.IntegerField, s.BooleanField, s.ChoiceField}


@lru_cache(maxsize=1)
def family_inventory():
    found, gaps = [], {}
    for operation in operations():
        if operation.method not in {"POST", "PUT", "PATCH"} or not hasattr(operation.callback, "cls"):
            continue
        try:
            schemas, _gap = request_schemas(operation)
        except Exception as error:
            gaps[operation.key] = f"{type(error).__name__}: {error}"
            continue  # Still uncovered by the universal HTTP guard.
        if any(getattr(getattr(schema if isinstance(schema, type) else type(schema), "Meta", None),
                       "model", None) is Category for schema in schemas):
            found.append(operation)
    return tuple(found), gaps


def family_operations():
    return family_inventory()[0]


# 2d4979959 (backend-B15-r2 F2): the duplicate-slug check reads the space named in the URL, so the list view
# gates that space (standing, then the module: no standing and an unused id are the same bare 404) before
# validation, then runs the mixin's own create unchanged. perform_create repeats the same gate. Any other edit to
# the override fails this pin and needs its own reviewed HTTP contract.
REVIEWED_CREATE = {"CategoryListCreateView": ast.dump(ast.parse(textwrap.dedent('''
    def create(self, request, *args, **kwargs):
        gate_local_space(request.user, rbac.Action.EDIT_INVENTORY, self.kwargs["makerspace_id"], "public_inventory")
        return super().create(request, *args, **kwargs)
    ''')))}


def reviewed_handler(cls, action, generic):
    if getattr(cls, action) is getattr(generic, action):
        return True
    pinned = REVIEWED_CREATE.get(cls.__name__) if action == "create" else None
    own = cls.__dict__.get(action)
    return (pinned is not None and own is not None and getattr(super(cls, cls), action) is getattr(generic, action)
            and ast.dump(ast.parse(textwrap.dedent(inspect.getsource(own)))) == pinned)


def contract(operation):
    schemas, gap = request_schemas(operation)
    assert gap is None and schemas, operation.key
    kinds = {schema if isinstance(schema, type) else type(schema) for schema in schemas}
    assert len(kinds) == 1, (operation.key, "Different input variants need a complete variant corpus")
    schema = kinds.pop()
    root = schema()
    assert root.Meta.model is Category
    assert all(type(field) in SCALARS for field in root.fields.values() if not field.read_only), (
        operation.key, "New nested/custom input needs its HTTP/persistence oracle")
    for name, field in root.fields.items():
        if not field.read_only:
            assert field.source == name and root.Meta.model._meta.get_field(name).concrete
    cls = operation.callback.cls
    method = operation.method.lower()
    generic = mixins.CreateModelMixin if method == "post" else mixins.UpdateModelMixin
    action = "create" if method == "post" else "update"
    assert reviewed_handler(cls, action, generic), operation.key
    handler = getattr(cls, method)
    # Subclasses cannot silently replace HTTP dispatch while keeping the mixin.
    from rest_framework import generics
    standards = [getattr(base, method, None) for base in (
        generics.CreateAPIView, generics.ListCreateAPIView, generics.UpdateAPIView,
        generics.RetrieveUpdateAPIView, generics.RetrieveUpdateDestroyAPIView)]
    assert inspect.unwrap(handler) in [inspect.unwrap(item) for item in standards if item is not None], (
        operation.key, "Custom method needs a reviewed HTTP contract")
    hook = getattr(cls, "perform_" + action)
    tree = ast.parse(textwrap.dedent(inspect.getsource(inspect.unwrap(hook))))
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Attribute) and node.func.attr == "record"
             and isinstance(node.func.value, ast.Name) and node.func.value.id == "audit"]
    assert len(calls) == 1 and len(calls[0].args) >= 2, operation.key
    literal = calls[0].args[1]
    assert isinstance(literal, ast.Constant) and isinstance(literal.value, str), operation.key
    assert literal.value == "category." + ("created" if method == "post" else "updated")
    return schema, 201 if method == "post" else 200, literal.value


def prepare(operation, world, transport):
    schema, _status, _action = contract(operation)
    values = {name: sample(field, world, name) for name, field in schema().fields.items()
              if not field.read_only}
    values["slug"] = "d09-" + uuid4().hex
    return prepare_operation(operation, world, transport=transport, values=values)


def snapshot():
    return {model._meta.label: list(model.objects.order_by("pk").values())
            for model in (Category, InventoryProduct, AuditLog)}


def field_codes(value):
    if isinstance(value, dict):
        return {name: field_codes(item) for name, item in value.items()}
    if isinstance(value, list):
        return [field_codes(item) for item in value]
    return value.code


def wire(prepared, body):
    assert connection.get_autocommit() and not connection.in_atomic_block, "D09 HTTP needs committed setup (613)"
    cache.clear()
    data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
    return prepared.world.client.generic(prepared.method, prepared.url, data,
                                         content_type="application/json")


def assert_json(response):
    assert response["Content-Type"] == "application/json"
    assert json.loads(response.content) == response.data


def assert_json_rendered(response):
    """Decision 944: the RENDERED body must equal the JSON encoding of response.data, so raw datetimes/decimals in a
    payload compare through the platform encoder instead of failing strict `loads(content) == data` equality."""
    from rest_framework.utils.encoders import JSONEncoder

    assert response["Content-Type"] == "application/json"
    assert json.loads(response.content) == json.loads(json.dumps(response.data, cls=JSONEncoder))


def assert_success(operation, prepared, expected, before, response):
    schema, status, action = contract(operation)
    assert (response.status_code, response.data.get("code")) == (status, None), response.data
    assert_json(response)
    row = Category.objects.get(pk=response.data["id"])
    assert row.makerspace_id == prepared.world.space.pk
    assert response.data["makerspace"] == row.makerspace_id
    for name, value in expected.validated_data.items():
        assert getattr(row, name) == value, (operation.key, name, "stored value changed")
        assert response.data[name] == (None if value is None else schema().fields[name].to_representation(value))
    assert "__CENSUS_D09_UNKNOWN__" not in response.data
    prior = {entry["id"] for entry in before[AuditLog._meta.label]}
    emitted = AuditLog.objects.exclude(pk__in=prior).order_by("pk")
    assert list(emitted.values_list("action", "actor_id", "makerspace_id", "target_type", "target_id")) == [
        (action, prepared.world.actor.pk, prepared.world.space.pk, Category._meta.label_lower, str(row.pk))]
    after_audits = list(AuditLog.objects.order_by("pk").values())
    assert list(InventoryProduct.objects.order_by("pk").values()) == before[InventoryProduct._meta.label]
    old = {entry["id"]: entry for entry in before[Category._meta.label]}
    current = {entry["id"]: entry for entry in Category.objects.order_by("pk").values()}
    assert set(current) == (set(old) | {row.pk})
    assert {key: value for key, value in current.items() if key != row.pk} == {
        key: value for key, value in old.items() if key != row.pk}
    if row.pk in old:
        for name, value in old[row.pk].items():
            if name not in expected.validated_data and name != "updated_at":
                assert current[row.pk][name] == value, (operation.key, name, "Unsubmitted field changed")
    assert list(AuditLog.objects.filter(pk__in=prior).order_by("pk").values()) == before[AuditLog._meta.label]
    # Exercise the actual detail/read serializer and JSON renderer after storage.
    if operation.method == "POST":
        detail = [op for op in family_operations() if op.method == "PATCH"]
        assert detail, "The category aggregate lost its persisted read route"
        for target in detail:
            from tests.census.adapters.d09_factory import mounted_path
            path = mounted_path(target, prepared.world, bindings={"pk": row.pk})
            assert resolve(path).func is target.callback
            fetched = prepared.world.client.get(path)
            assert (fetched.status_code, fetched.data.get("code")) == (200, None)
            assert_json(fetched)
            assert fetched.data == response.data
    else:
        fetched = prepared.world.client.get(prepared.url)
        assert (fetched.status_code, fetched.data.get("code")) == (200, None)
        assert_json(fetched)
        assert fetched.data == response.data
    assert list(AuditLog.objects.order_by("pk").values()) == after_audits


def run(operation, world, transport, change=None, *, errors=None, wire_code=None, raw=None, drop=(), refusal=None):
    """One committed probe; each function-scoped world is flushed by Django."""
    saved = dict(world.objects)
    try:
        prepared = prepare(operation, world, transport)
        body = deepcopy(prepared.body)
        if change is not None:
            body.update(deepcopy(change))
        for name in drop:
            body.pop(name)
        expected = None
        if errors is None and wire_code is None and refusal is None:
            instance = Category.objects.get(pk=resolve(prepared.url).kwargs["pk"]) if operation.method == "PATCH" else None
            expected = instantiate(prepared.serializer, data=deepcopy(body),
                                   instance=instance, context=prepared.serializer.context,
                                   partial=operation.method == "PATCH")
            assert expected.is_valid() is True, (operation.key, expected.errors)
        before = snapshot()
        response = wire(prepared, raw(prepared) if callable(raw) else raw if raw is not None else body)
        if refusal is not None:
            assert (response.status_code, response.data.get("code")) == refusal, response.data
            assert snapshot() == before
        elif errors is not None or wire_code is not None:
            assert response.status_code == 400, response.data
            if wire_code is not None:
                assert response.data["code"] == wire_code
            else:
                assert field_codes(response.data) == errors
            assert snapshot() == before
        else:
            assert_success(operation, prepared, expected, before, response)
    finally:
        world.objects.clear()
        world.objects.update(saved)
        for row in {id(row): row for row in saved.values()}.values():
            row.refresh_from_db()

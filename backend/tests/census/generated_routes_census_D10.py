"""Source-derived mounted families; unresolved pipeline facts stay exact-key gaps."""
import ast
from collections import Counter
import inspect
from functools import lru_cache

from rest_framework import generics, mixins, serializers
from rest_framework.views import APIView

from tests.census.generated_source_census_D10 import SourceGap
from tests.census.generated_source_census_D11 import graph, tree


def forwarding(function, *, verb, cls):
    """A wrapper may only return super().verb with the unchanged arguments."""
    from tests.census.generated_source_census_D11 import SourceGap as D11Gap
    if hasattr(function, "__wrapped__"):
        raise SourceGap("decorated forwarding wrapper needs its exact execution proof")
    try:
        node = tree(function)
    except D11Gap as error:
        raise SourceGap(str(error)) from error
    body = list(node.body)
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        body.pop(0)
    if len(body) != 1 or not isinstance(body[0], ast.Return) or not isinstance(body[0].value, ast.Call):
        raise SourceGap("custom handler needs a complete response/effect grammar")
    call = body[0].value
    if (not isinstance(call.func, ast.Attribute) or call.func.attr != verb
            or not isinstance(call.func.value, ast.Call)
            or not isinstance(call.func.value.func, ast.Name) or call.func.value.func.id != "super"
            or call.func.value.args or call.func.value.keywords):
        raise SourceGap("handler must forward directly through zero-argument super")
    args = node.args
    if (args.posonlyargs or args.kwonlyargs or args.defaults or args.kw_defaults
            or len(args.args) < 2 or args.args[0].arg != "self"):
        raise SourceGap("forwarding signature needs its own argument-binding proof")
    expected = [ast.Name(id=item.arg, ctx=ast.Load()) for item in args.args[1:]]
    if args.vararg:
        expected.append(ast.Starred(value=ast.Name(id=args.vararg.arg, ctx=ast.Load()), ctx=ast.Load()))
    keywords = [ast.keyword(arg=None, value=ast.Name(id=args.kwarg.arg, ctx=ast.Load()))] if args.kwarg else []
    if ([ast.dump(item) for item in call.args] != [ast.dump(item) for item in expected]
            or [ast.dump(item) for item in call.keywords] != [ast.dump(item) for item in keywords]):
        raise SourceGap("forwarding changed request, args or kwargs")
    owner = next((base for base in cls.__mro__ if base.__dict__.get(function.__name__) is function), None)
    if owner is None:
        raise SourceGap("forwarding owner is unresolved")
    return getattr(super(owner, cls), verb, None)


def scalar_reason(route):
    cls = route.view_cls
    if route.method != "GET" or cls is None:
        raise SourceGap("GET with a concrete DRF class required")
    if cls.dispatch is not APIView.dispatch or cls.finalize_response is not APIView.finalize_response:
        raise SourceGap("custom dispatch/finalization needs its response grammar")
    if getattr(cls, "retrieve", None) is not mixins.RetrieveModelMixin.retrieve:
        raise SourceGap("not the unchanged one-object DRF retrieve family; list/protocol constructor required")
    standard = {generics.RetrieveAPIView.get, generics.RetrieveUpdateAPIView.get,
                generics.RetrieveDestroyAPIView.get, generics.RetrieveUpdateDestroyAPIView.get,
                mixins.RetrieveModelMixin.retrieve}
    handler, visited = route.handler, set()
    while handler not in standard:
        if handler in visited or not inspect.isfunction(handler):
            raise SourceGap("finite inherited scalar handler chain required")
        visited.add(handler)
        handler = forwarding(handler, verb="get", cls=cls)
    if (getattr(cls, "get_serializer", None) is not generics.GenericAPIView.get_serializer
            or getattr(cls, "get_serializer_class", None) is not generics.GenericAPIView.get_serializer_class):
        raise SourceGap("custom serializer selection needs its response grammar")
    schema = getattr(cls, "serializer_class", None)
    if (not inspect.isclass(schema) or not issubclass(schema, serializers.BaseSerializer)
            or issubclass(schema, serializers.ListSerializer)
            or schema.__new__ is not serializers.BaseSerializer.__new__
            or schema.to_representation not in {serializers.Serializer.to_representation,
                                               serializers.ModelSerializer.to_representation}):
        raise SourceGap("one unchanged scalar serializer representation required")
    # __init__/data overrides can change many=True or the root response shape.
    if schema.__init__ is not serializers.BaseSerializer.__init__:
        raise SourceGap("custom serializer initialization needs its response grammar")
    if inspect.getattr_static(schema, "data") not in {
            inspect.getattr_static(serializers.Serializer, "data"),
            inspect.getattr_static(serializers.BaseSerializer, "data")}:
        raise SourceGap("custom serializer.data needs its response grammar")
    return (f"{cls.__module__}.{cls.__name__}: complete unchanged/argument-preserving GET chain "
            f"retrieves exactly one object with {schema.__module__}.{schema.__name__}; no row-list root.")


def non_state_reason(operation):
    """Reuse D11's strict plain-model projection; never enroll lifecycle models."""
    from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
    from tests.census.generated_contracts_census_D11 import compile_plan
    from tests.census.generated_source_census_D11 import SourceGap as D11Gap

    try:
        plan = compile_plan(operation)
        calls = graph(plan.roots, operation.callback.cls)
    except (D11Gap, UnsupportedAdapter) as error:
        raise SourceGap(str(error)) from error
    except TypeError as error:
        # The shared compiler hashes resolved call targets. Callable validators
        # can be unhashable; that is an unresolved source fact, never a reason.
        trace = error.__traceback__
        while trace is not None:
            frame = trace.tb_frame
            target = frame.f_locals.get("target")
            if (frame.f_globals.get("__name__") == "tests.census.generated_source_census_D11"
                    and frame.f_code.co_name == "graph" and callable(target)
                    and str(error).startswith("unhashable type:")):
                raise SourceGap(f"{operation.view_key}: callable {type(target).__module__}."
                                f"{type(target).__name__} needs an inspectable no-lifecycle projection") from error
            trace = trace.tb_next
        raise
    from django.db import models
    from django.shortcuts import get_object_or_404
    from django.utils import timezone
    from apps.accounts import rbac
    from apps.admin_api.permissions import require_action
    from apps.audit.services import record
    from apps.makerspaces.guards import require_feature, require_module, require_module_locked
    from rest_framework.response import Response
    if (not issubclass(plan.schema, serializers.ModelSerializer)
            or plan.schema.create is not serializers.ModelSerializer.create
            or plan.schema.update is not serializers.ModelSerializer.update):
        raise SourceGap("DTO/custom persistence needs its complete no-lifecycle projection")
    for name in ("__init__", "run_validation", "to_internal_value", "run_validators", "to_representation", "get_fields"):
        if getattr(plan.schema, name) is not getattr(serializers.ModelSerializer, name):
            raise SourceGap(f"custom serializer {name} needs its no-lifecycle effect proof")
    checked = plan.schema()
    validators = [getattr(plan.schema, name) for name in dir(plan.schema)
                  if (name == "validate" or name.startswith("validate_"))
                  and getattr(getattr(plan.schema, name), "__module__", "").startswith("apps.")]
    if validators:
        from tests.census.generated_source_census_D11 import SourceGap as D11Gap
        try:
            calls += graph(validators, plan.schema)
        except D11Gap as error:
            raise SourceGap(str(error)) from error
    for field in checked.fields.values():
        if (type(field).__module__ not in {"rest_framework.fields", "rest_framework.relations"}
                or isinstance(field, serializers.SerializerMethodField)):
            raise SourceGap("custom/nested/computed serializer field needs its no-lifecycle effect proof")
    for validator in [*checked.validators, *(item for field in checked.fields.values() for item in field.validators)]:
        module = getattr(validator, "__module__", type(validator).__module__)
        if not module.startswith(("django.", "rest_framework.")):
            raise SourceGap("custom field/object validator needs its no-lifecycle effect proof")
    if plan.family not in {"model_create", "model_update"} or any(
            field.name in {"state", "status"} for field in plan.model._meta.concrete_fields):
        raise SourceGap("deletion/cascades and every state/status column require an owning-lifecycle proof")
    if type(plan.model._default_manager.get_queryset()) is not models.QuerySet:
        raise SourceGap("custom querysets require their complete no-lifecycle effect proof")
    receiver = ast.unparse(plan.mutation.node.func.value)
    rebound = [node for node in ast.walk(tree(plan.mutation.function)) if isinstance(node, ast.Name)
               and node.id == receiver and isinstance(node.ctx, (ast.Store, ast.Del))]
    if rebound and (plan.constructor is None or len(rebound) != 1):
        raise SourceGap("rebound serializer receiver needs its exact identity projection")
    ports = {require_action, record, require_feature, require_module, require_module_locked,
             rbac.can, rbac.scope_by_action, rbac.scope_by_makerspace,
             get_object_or_404, timezone.now, Response, plan.schema}
    inspected = {site.function for site, _target, _local in calls}
    for site, target, _local in calls:
        if target is not None:
            if not any(target is port for port in ports) and not any(target is function for function in inspected):
                raise SourceGap(f"{site.location}: opaque resolved call needs its no-lifecycle effect proof")
            continue
        func = site.node.func
        dictionary_get = (isinstance(func, ast.Attribute) and func.attr == "get"
                          and ast.unparse(func.value) in {"serializer.validated_data", "self.kwargs"})
        serializer_call = (isinstance(func, ast.Attribute) and func.attr in {"save", "is_valid"}
                           and ast.unparse(func.value) == receiver and site.function is plan.mutation.function)
        if not dictionary_get and not serializer_call:
            raise SourceGap(f"{site.location}: unresolved call {ast.unparse(func)} needs a no-lifecycle proof")
        if func.attr == "save" and (site.function is not plan.mutation.function
                                    or site.node.lineno != plan.mutation.node.lineno):
            raise SourceGap(f"{site.location}: unprojected save needs an owning-workflow proof")
    return (f"{operation.view_key}: {plan.family} persists only {plan.model._meta.label}, which has no "
            "choice-backed state/status; standard serializer/model/manager persistence, no save signals, "
            f"one projected mutation and audit {plan.action!r}; no state-machine command.")


@lru_cache(maxsize=1)
def read_inventory():
    from tests.census.discovery_census_D10 import read_routes
    reasons, gaps = {}, {}
    sizes = Counter(route.view_cls.__module__ for route in read_routes())
    for route in sorted(read_routes(), key=lambda item: (-sizes[item.view_cls.__module__], item.key)):
        try:
            reasons[route.key] = scalar_reason(route)
        except SourceGap as error:
            gaps[route.key] = str(error)
    assert set(reasons).isdisjoint(gaps)
    assert set(reasons) | set(gaps) == {route.key for route in read_routes()}
    return reasons, gaps


@lru_cache(maxsize=1)
def write_inventory():
    from tests.census.discovery_census_D10 import http_routes
    from tests.census.input_inventory_census_D09 import operations
    operations_by_mount = {}
    for op in operations():
        operations_by_mount.setdefault((op.path, op.method, getattr(op.callback, "cls", None)), []).append(op)
    reasons, gaps = {}, {}
    sizes = Counter(route.view_cls.__module__ for route in http_routes() if route.method != "GET")
    for route in sorted(http_routes(), key=lambda item: (-sizes[item.view_cls.__module__], item.key)):
        if route.method == "GET":
            continue
        matching = operations_by_mount.get((route.template, route.method, route.view_cls), [])
        try:
            if len(matching) != 1:
                raise SourceGap("exact D09 mount/callback binding required")
            operation = matching[0]
            if operation.name != route.name:
                raise SourceGap("exact namespace/name binding required")
            reasons[route.key] = non_state_reason(operation)
        except SourceGap as error:
            gaps[route.key] = str(error)
    assert set(reasons).isdisjoint(gaps)
    assert set(reasons) | set(gaps) == {route.key for route in http_routes() if route.method != "GET"}
    return reasons, gaps

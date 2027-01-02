"""Generate model-write contracts from implementations, never route-name tables."""
import ast
import inspect
from dataclasses import dataclass

from django.db import models
from django.core.exceptions import FieldDoesNotExist
from rest_framework import generics, mixins, serializers as s

from tests.census.generated_source_census_D11 import (
    SourceGap, graph, keyword, literal, reference, tree, unconditional,
)


@dataclass(frozen=True)
class Plan:
    family: str
    schema: object
    model: object
    status: int
    action: str
    actions: tuple
    gates: tuple
    mutation: object
    target: str
    roots: tuple
    partial: bool
    constructor: object = None
    singleton: object = None


def required(condition, reason):
    if not condition:
        raise SourceGap(reason)


def roots_for(operation):
    cls = operation.callback.cls
    required(not getattr(operation.callback, "actions", None),
             f"{operation.key}: ViewSet action dispatch needs its exact persistence roots")
    method = operation.method.lower()
    required(callable(getattr(cls, method, None)), f"{operation.key}: declared HTTP handler source required")
    from tests.census.generated_reviews_census_D09 import implementation as reviewed_implementation
    handler = reviewed_implementation(getattr(cls, method))  # D11's unwrap plus the reviewed decorator projections
    verb = {"POST": "create", "PATCH": "update", "PUT": "update", "DELETE": "destroy"}[operation.method]
    mixin = {"create": mixins.CreateModelMixin, "update": mixins.UpdateModelMixin,
             "destroy": mixins.DestroyModelMixin}[verb]
    if getattr(cls, verb, None) is getattr(mixin, verb):
        standards = [getattr(base, method, None) for base in (
            generics.ListCreateAPIView, generics.CreateAPIView, generics.UpdateAPIView,
            generics.RetrieveUpdateAPIView, generics.RetrieveUpdateDestroyAPIView,
            generics.RetrieveDestroyAPIView, generics.DestroyAPIView)]
        if handler not in standards:
            body = tree(handler).body
            required(len(body) == 1 and isinstance(body[0], ast.Return) and isinstance(body[0].value, ast.Call),
                     f"{operation.key}: custom DRF dispatch needs its complete effect contract")
            call = body[0].value
            required(isinstance(call.func, ast.Attribute) and call.func.attr in {
                method, verb, "partial_update" if method == "patch" else verb},
                f"{operation.key}: handler does not forward to the standard DRF write")
            owner = call.func.value
            required(isinstance(owner, ast.Name) and owner.id == "self" or
                     isinstance(owner, ast.Call) and isinstance(owner.func, ast.Name) and owner.func.id == "super",
                     f"{operation.key}: unknown DRF forwarding receiver")
        roots = [getattr(cls, "perform_" + verb)]
        names = ("get_serializer_context",) if verb == "create" else ("get_object", "get_queryset", "get_serializer_context")
        roots += [getattr(cls, name) for name in names
                  if getattr(getattr(cls, name, None), "__module__", "").startswith("apps.")]
        required(all(getattr(root, "__module__", "").startswith("apps.") for root in roots),
                 f"{operation.key}: missing application-owned persistence/audit hook")
        return tuple(roots), verb
    return (handler,), "direct"


def authority(calls):
    from apps.accounts import rbac
    from apps.admin_api.permissions import require_action
    from apps.makerspaces.capabilities import FEATURES
    from apps.makerspaces.guards import feature_off, require_feature, require_module, require_module_locked
    from apps.makerspaces.module_registry import BY_KEY
    from apps.makerspaces.platform import feature_enabled

    actions, gates = set(), set()
    for site, target, local in calls:
        if any(target is port for port in (require_action, rbac.can)):
            required(len(site.node.args) >= 2, f"{site.location}: positional RBAC action required")
            action = literal(site, site.node.args[1], local)
            required(action in rbac.ALL_ACTIONS, f"{site.location}: unregistered RBAC action {action}")
            actions.add(action)
        if any(target is port for port in (require_module, require_module_locked, require_feature)):
            required(len(site.node.args) >= 2, f"{site.location}: positional module/capability required")
            gate = literal(site, site.node.args[1], local)
            registry = FEATURES if target is require_feature else BY_KEY
            required(gate in registry, f"{site.location}: unregistered gate {gate}")
            required(unconditional(site), f"{site.location}: conditional gate needs a branch witness")
            gates.add(gate)
        if target is feature_off:
            branches = [parent for parent in site.parents if isinstance(parent, ast.If)]
            predicate = branches[-1].test if branches else None
            required(isinstance(predicate, ast.UnaryOp) and isinstance(predicate.op, ast.Not)
                     and isinstance(predicate.operand, ast.Call) and reference(predicate.operand.func, local) is feature_enabled,
                     f"{site.location}: feature refusal needs its explicit negative feature_enabled predicate")
            gate = literal(site, site.node.args[0], local)
            required(gate in FEATURES and len(predicate.operand.args) >= 2
                     and literal(site, predicate.operand.args[1], local) == gate,
                     f"{site.location}: feature predicate/refusal key binding is unresolved")
            gates.add(gate)
    required(actions, "No source-proven RBAC action; identity/subject/setting authority needs its own constructor")
    required(gates, "No explicit registered module/capability gate proven in the owning helper graph")
    return tuple(sorted(actions)), tuple(sorted(gates))


def model_schema(operation, view, inspector, calls):
    from tests.census.adapters.d10_factory import input_serializer
    from tests.census.input_inventory_census_D09 import schema_variants
    if operation.method == "DELETE":
        schema = getattr(view, "serializer_class", None)
        if schema is None:
            required(inspector.get_request_serializer() is None,
                     f"{operation.key}: direct deletion must declare a bodyless OpenAPI request")
            schema = s.Serializer
    else:
        schema = input_serializer(view, operation.callback, operation.method, operation.path, operation.name)
    required(inspect.isclass(schema) and issubclass(schema, s.Serializer),
             f"{operation.key}: input/lookup schema is not one concrete Serializer")
    declared = schema_variants(inspector.get_request_serializer())
    if operation.method != "DELETE" and declared:
        required({item if inspect.isclass(item) else type(item) for item in declared} == {schema},
                 f"{operation.key}: declared/runtime input variants disagree")
    model = getattr(getattr(schema, "Meta", None), "model", None)
    if model is None and operation.method == "DELETE":
        from tests.census.generated_bindings_census_D11 import lookup_model
        model = lookup_model(calls)
    if model is None:
        # DTO inputs can still project directly into a canonical ORM create.
        # Resolve the class/manager from source; never infer a model from HTTP.
        managers = [reference(site.node.func.value, local) for site, _target, local in calls
                    if isinstance(site.node.func, ast.Attribute) and site.node.func.attr == "create"]
        candidates = {manager.model for manager in managers if isinstance(manager, models.Manager)}
        required(len(candidates) == 1, f"{operation.key}: DTO needs one source-proven ORM create model")
        model = candidates.pop()
    required(inspect.isclass(model) and issubclass(model, models.Model),
             f"{schema.__module__}.{schema.__name__}: concrete persisted Meta.model required")
    required(model.save is models.Model.save, f"{model._meta.label}: custom model.save effect projection required")
    required(inspect.unwrap(model._default_manager.create) is models.QuerySet.create,
             f"{model._meta.label}: custom manager create needs an effect projection")
    from tests.census.generated_reviews_census_D09 import lifecycle_born_in_default
    required(not any(field.name in {"state", "status"} and field.choices for field in model._meta.concrete_fields)
             or lifecycle_born_in_default(model, calls),
             f"{model._meta.label}: lifecycle requires an owning-workflow effect projection")
    from django.db.models.signals import post_save, pre_save
    required(not (post_save.has_listeners(model) or pre_save.has_listeners(model)),
             f"{model._meta.label}: save signals require complete child-effect projections")
    if issubclass(schema, s.ModelSerializer):
        required(schema.create is s.ModelSerializer.create and schema.update is s.ModelSerializer.update,
                 f"{schema.__module__}.{schema.__name__}: custom serializer persistence needs an owning-service projection")
    required(schema.save is s.BaseSerializer.save and schema.__new__ is s.BaseSerializer.__new__,
             f"{schema.__module__}.{schema.__name__}: custom save/constructor dispatch needs a source projection")
    try:
        fields = schema().fields
    except (KeyError, AttributeError) as error:
        raise SourceGap(f"{schema.__module__}.{schema.__name__}: declared constructor context needed: {error}") from error
    for name, field in fields.items():
        if field.read_only:
            continue
        required(field.source == name, f"{schema.__name__}.{name}: indirect field persistence needs a projection")
        try:
            column = model._meta.get_field(name)
        except FieldDoesNotExist as error:
            raise SourceGap(f"{schema.__name__}.{name}: nonmodel field needs its persistence projection") from error
        required(column.concrete and not column.many_to_many,
                 f"{model._meta.label}.{name}: nested/relation collection needs child effects")
        required(not isinstance(field, (s.BaseSerializer, s.FileField)),
                 f"{schema.__name__}.{name}: nested/file protocol needs an effect constructor")
    return schema, model


def compile_plan(operation):
    from apps.admin_api.permissions import IsActiveStaff
    from apps.audit.services import record
    from tests.census.adapters.d09_schema import schema_view

    cls = getattr(operation.callback, "cls", None)
    required(cls is not None, f"{operation.key}: admitted Django form/protocol, CSRF and mutation oracle required")
    required(IsActiveStaff in cls.permission_classes, f"{operation.key}: nonstaff/identity proof constructor required")
    required(not getattr(operation.callback, "initkwargs", {}),
             f"{operation.key}: mounted constructor branches need an explicit source projection")
    roots, verb = roots_for(operation)
    view, inspector = schema_view(operation)
    calls = graph(roots, cls)
    schema, model = model_schema(operation, view, inspector, calls)
    validators = [getattr(schema, name) for name in dir(schema)
                  if (name == "validate" or name.startswith("validate_"))
                  and getattr(getattr(schema, name), "__module__", "").startswith("apps.")]
    if validators:
        calls += graph(validators, schema)
    actions, gates = authority(calls)
    audits = [(site, local) for site, target, local in calls if target is record]
    required(len(audits) == 1, f"{operation.key}: {len(audits)} audit emitters need a complete branch/multiplicity oracle")
    audit, local = audits[0]
    required(unconditional(audit), f"{audit.location}: conditional audit needs a branch-specific effect oracle")
    required(len(audit.node.args) >= 2, f"{audit.location}: exact audit action required")
    action = literal(audit, audit.node.args[1], local)
    required(isinstance(action, str) and action.strip(), f"{audit.location}: nonempty exact audit action required")
    target = keyword(audit, "target")
    required(isinstance(target, ast.Name), f"{audit.location}: audit target must be the persisted named model")
    mutations = [(site, local) for site, _target, local in calls if isinstance(site.node.func, ast.Attribute)
                 and site.node.func.attr in {"save", "delete", "create", "update", "bulk_create", "bulk_update",
                                            "get_or_create", "update_or_create"}]
    from tests.census.generated_mutations_census_D11 import singleton_lookup
    singleton = singleton_lookup(operation, model, mutations, audit, target.id)
    if singleton is not None:
        mutations = [(site, local) for site, local in mutations if site is not singleton]
    required(len(mutations) == 1, f"{operation.key}: {len(mutations)} persistence calls need child/workflow effects")
    mutation, local = mutations[0]
    from tests.census.generated_mutations_census_D11 import persistence
    mode, status, partial, constructor = persistence(
        operation, cls, schema, model, calls, verb, mutation, audit, target.id, singleton=singleton)
    responses = inspector.get_response_serializers()
    declared_statuses = {int(code) for code in responses if str(code).isdigit() and 200 <= int(code) < 300} if (
        isinstance(responses, dict)) else set()
    required(declared_statuses == {status}, f"{operation.key}: exact OpenAPI success {status} missing/ambiguous")
    if verb == "direct":
        response_calls = [(site, local) for site, ref, local in calls if getattr(ref, "__name__", "") == "Response"]
        required(len(response_calls) == 1, f"{operation.key}: one unconditional response required")
        site, local = response_calls[0]
        value = keyword(site, "status")
        actual = 200 if value is None else literal(site, value, local)
        required(actual == status and unconditional(site), f"{site.location}: response differs from declared success")
    return Plan("model_" + mode, schema, model, status, action, actions, gates, mutation, target.id,
                roots, partial, constructor, singleton)

"""Exact persistence bindings for serializer saves, ORM creates and deletes."""
import ast

from django.db import models
from rest_framework import generics, serializers

from tests.census.generated_source_census_D11 import (
    SourceGap, assignment_name, keyword, literal, namespace, reference, sites, unconditional,
)


def require(condition, site, fact):
    if not condition:
        site.missing(fact)


def serializer_binding(mutation, cls, schema, receiver):
    constructors = [site for site in sites(mutation.function) if isinstance(site.node, ast.Call)
                    and reference(site.node.func, namespace(mutation.function, cls)) is schema
                    and keyword(site, "data") is not None]
    require(len(constructors) == 1, mutation, "one declared request serializer constructor required")
    constructor = constructors[0]
    require(all(item.arg in {"data", "instance", "partial", "context"} for item in constructor.node.keywords),
            constructor, "serializer constructor options need their own dispatch projection")
    require(assignment_name(constructor) == receiver, mutation, "mutation input is not the declared request serializer")
    require(ast.unparse(keyword(constructor, "data")) in {"request.data", "self.request.data"},
            constructor, "request-to-service data transformation needs a field projection")
    require(constructor.node.lineno < mutation.node.lineno and unconditional(constructor),
            constructor, "request serializer must unconditionally precede persistence")
    validations = [site for site in sites(mutation.function) if isinstance(site.node, ast.Call)
                   and isinstance(site.node.func, ast.Attribute) and site.node.func.attr == "is_valid"
                   and ast.unparse(site.node.func.value) == receiver
                   and isinstance(keyword(site, "raise_exception"), ast.Constant)
                   and keyword(site, "raise_exception").value is True and unconditional(site)]
    require(len(validations) == 1 and constructor.node.lineno < validations[0].node.lineno < mutation.node.lineno,
            mutation, "complete raising validation must precede persistence")
    local = namespace(mutation.function, cls)
    partial_node = keyword(constructor, "partial")
    partial = False if partial_node is None else literal(constructor, partial_node, local)
    require(type(partial) is bool, constructor, "partial mode is not a proven boolean")
    return constructor, partial


def singleton_lookup(operation, model, mutations, audit, target):
    """Admit only the existing row of a tenant-unique get_or_create + save."""
    if len(mutations) != 2 or operation.method not in {"PUT", "PATCH"}:
        return None
    lookups = [(site, local) for site, local in mutations if site.node.func.attr == "get_or_create"]
    if len(lookups) != 1:
        return None
    site, local = lookups[0]
    from tests.census.adapters.d07_models import model_reference
    require(model_reference(site.node.func.value, local, {}) is model, site, "singleton lookup model is unresolved")
    tenant = next((field for field in model._meta.concrete_fields if field.name == "makerspace"), None)
    require(tenant is not None and tenant.unique and tenant.is_relation, site,
            "singleton lookup requires a database-unique makerspace relation")
    require(not site.node.args and {item.arg for item in site.node.keywords} == {"makerspace"}, site,
            "singleton lookup needs exactly its tenant key, with no defaults or extra state")
    parents = [parent for parent in site.parents if isinstance(parent, ast.Assign)]
    require(len(parents) == 1 and len(parents[0].targets) == 1
            and isinstance(parents[0].targets[0], ast.Tuple)
            and len(parents[0].targets[0].elts) == 2
            and isinstance(parents[0].targets[0].elts[0], ast.Name)
            and parents[0].targets[0].elts[0].id == target, site,
            "singleton tuple must bind the exact audited target")
    require(unconditional(site) and site.function is audit.function, site,
            "singleton lookup needs an unconditional same-handler binding")
    return site


def persistence(operation, cls, schema, model, calls, verb, mutation, audit, target, *, singleton=None):
    require(unconditional(mutation), mutation, "conditional persistence needs a state constructor")
    require(mutation.function is audit.function, mutation, "cross-helper target binding is unresolved")
    receiver = mutation.node.func.value
    kind = mutation.node.func.attr
    constructor = None
    partial = operation.method == "PATCH" if verb != "direct" else False
    if kind == "delete":
        require(operation.method == "DELETE" and isinstance(receiver, ast.Name) and receiver.id == target,
                mutation, "deletion must target exactly the audited model")
        # This constructor uses DRF's source-defined missing-object 404. Custom
        # lookups can change the response or perform work before the lookup.
        if verb == "direct":
            from tests.census.generated_bindings_census_D11 import lookup_binding
            lookup = lookup_binding(model, calls, mutation, target)
            require(lookup.node.lineno < audit.node.lineno, audit, "deletion audit must follow the target lookup")
        else:
            require(verb == "destroy" and cls.get_object is generics.GenericAPIView.get_object,
                    mutation, "deletion needs standard DRF get_object or a reviewed lookup/refusal projection")
        require(getattr(cls, "lookup_field", "pk") == "pk" and getattr(cls, "lookup_url_kwarg", None) in {None, "pk"},
                mutation, "deletion refusal needs a pk lookup binding")
        require(model.delete is models.Model.delete, mutation,
                "custom model.delete needs its complete effect projection")
        require(not mutation.node.args and not mutation.node.keywords, mutation,
                "delete options need their own effect projection")
        mode, status = "destroy", 204
    else:
        if kind == "create":
            local = namespace(mutation.function, cls)
            require(operation.method == "POST" and reference(receiver, local) is model._default_manager,
                    mutation, "ORM creation must use the declared model's canonical manager")
            expansions = [item.value for item in mutation.node.keywords if item.arg is None]
            require(len(expansions) == 1 and isinstance(expansions[0], ast.Attribute)
                    and expansions[0].attr == "validated_data" and isinstance(expansions[0].value, ast.Name),
                    mutation, "ORM create needs exactly one untransformed serializer.validated_data expansion")
            receiver_name = expansions[0].value.id
            require(not mutation.node.args, mutation, "ORM create positional arguments need a field projection")
        else:
            require(kind == "save" and isinstance(receiver, ast.Name), mutation,
                    "custom persistence needs a service projection")
            require(issubclass(schema, serializers.ModelSerializer), mutation,
                    "DTO save requires an owning-service persistence projection")
            receiver_name = receiver.id
        if verb == "direct":
            constructor, partial = serializer_binding(mutation, cls, schema, receiver_name)
        else:
            require(receiver_name == "serializer", mutation, "nonstandard serializer binding")
        if singleton is not None:
            require(kind == "save" and constructor is not None and len(constructor.node.args) == 1
                    and isinstance(constructor.node.args[0], ast.Name) and constructor.node.args[0].id == target
                    and singleton.node.lineno < constructor.node.lineno, mutation,
                    "singleton serializer must update exactly the existing audited instance")
        elif verb == "direct" and operation.method in {"PUT", "PATCH"}:
            from tests.census.generated_bindings_census_D11 import update_binding
            update_binding(constructor, calls, model, target)
            rebound = [site for site in sites(mutation.function) if isinstance(site.node, ast.Assign)
                       and constructor.node.lineno < site.node.lineno < audit.node.lineno
                       and any(isinstance(left, ast.Name) and left.id == target for left in site.node.targets)
                       and site.node.value is not mutation.node]
            require(not rebound, mutation, "direct update target is rebound after instance binding")
            # A bare canonical save mutates precisely constructor.instance;
            # an assigned save must still bind the same audited name.
            if not any(isinstance(parent, ast.Expr) for parent in mutation.parents):
                require(assignment_name(mutation) == target, audit, "audit does not target the persisted result")
        else:
            require(assignment_name(mutation) == target, audit, "audit does not target the persisted result")
        require(mutation.node.lineno < audit.node.lineno, audit, "audit must follow the persisted change")
        mode = "singleton_update" if singleton is not None else "create" if operation.method == "POST" else "update"
        status = 201 if mode == "create" else 200
    # Include DELETE and helper bodies: silently changing a sibling or returning
    # early cannot be certified by a one-row projection.
    for root in {site.function for site, _ref, _local in calls}:
        changed = [site for site in sites(root) if isinstance(site.node, (ast.Assign, ast.AugAssign))
                   and any(isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store)
                           for node in ast.walk(site.node))]
        if changed:
            changed[0].missing("explicit attribute writes need an additional effect projection")
    early = [site for site in sites(mutation.function) if isinstance(site.node, ast.Return) and not unconditional(site)]
    if early:
        early[0].missing("conditional return can bypass the audited mutation")
    return mode, status, partial, constructor


def deletion_subject(plan, case):
    """Inspect Django's actual cascade graph without deleting or updating rows."""
    from django.db.models.deletion import Collector, ProtectedError, RestrictedError
    from django.db.models.signals import post_delete, pre_delete
    model, target = plan.model, case.target
    from apps.encryption.registry import fields_for
    from apps.encryption.signals import remove_deleted_source_indexes
    # The encryption receiver has no sender, so Django reports it as a listener on every model; it only acts on
    # models with blind-indexed fields. Judge the model's own listeners without it unless it can act here.
    blind = any(field.index_kind in {"bloom", "bloom_exact"} for field in fields_for(target))
    if not blind:
        post_delete.disconnect(remove_deleted_source_indexes)
    try:
        listened = pre_delete.has_listeners(model) or post_delete.has_listeners(model)
    finally:
        if not blind:
            post_delete.connect(remove_deleted_source_indexes)
    if listened:
        raise SourceGap(f"{model._meta.label}: delete signals need child-effect projections")
    collector = Collector(using=target._state.db)
    try:
        collector.collect([target])
    except (ProtectedError, RestrictedError) as error:
        raise SourceGap(f"{model._meta.label}:{target.pk}: protected/restricted children need a deletable fixture") from error
    data = {kind: {row.pk for row in rows} for kind, rows in collector.data.items() if rows}
    fast = [query.model._meta.label for query in collector.fast_deletes if query.exists()]
    updates = [field.model._meta.label + "." + field.name for (field, _value), batches in collector.field_updates.items()
               if any(batch.exists() if isinstance(batch, models.QuerySet) else bool(batch) for batch in batches)]
    private = [field.name for field in model._meta.private_fields]
    if data != {model: {target.pk}} or fast or updates or private:
        collected = {kind._meta.label: sorted(map(str, pks)) for kind, pks in data.items()}
        raise SourceGap(f"{model._meta.label}:{target.pk}: delete has cascades/field updates/private effects; "
                        f"needs exact projection for collected={collected}, fast={fast}, updates={updates}, private={private}")

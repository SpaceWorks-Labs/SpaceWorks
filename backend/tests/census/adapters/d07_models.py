"""Code-derived local child fixtures; ambiguity is an adapter gap, never a fake ID."""
import ast
import inspect
from functools import lru_cache
from uuid import uuid4

from django.core.exceptions import FieldDoesNotExist
from django.db import models, transaction

from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter


def model_reference(node, namespace, assignments, seen=frozenset()):
    from tests.census.inventory_census_D01 import resolve_reference
    reference = resolve_reference(node, namespace)
    if inspect.isclass(reference) and issubclass(reference, models.Model):
        return reference
    if isinstance(reference, (models.Manager, models.QuerySet)):
        return reference.model
    if isinstance(node, ast.Name):
        value = namespace.get(node.id)
        if inspect.isclass(value) and issubclass(value, models.Model):
            return value
        if node.id in assignments and node.id not in seen:
            return model_reference(assignments[node.id], namespace, assignments, seen | {node.id})
    if isinstance(node, ast.Attribute):
        owner = model_reference(node.value, namespace, assignments, seen)
        # `page.assets` is the related manager of a relation: its model is the
        # RELATED model, not the owner's (`Model.objects` is not a relation).
        try:
            field = owner._meta.get_field(node.attr) if owner is not None else None
        except FieldDoesNotExist:  # a manager/attribute name: keep the owner
            field = None
        return field.related_model if field is not None and field.is_relation else owner
    if isinstance(node, ast.IfExp):
        # `Model.objects.select_for_update() if lock else Model.objects`: both branches name one model.
        branches = {model_reference(item, namespace, assignments, seen) for item in (node.body, node.orelse)}
        return branches.pop() if len(branches) == 1 else None
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.BitOr, ast.BitAnd)):
        # `own | Model.objects.filter(...)`: Django joins two querysets of one model only, so one readable side is enough.
        sides = {model_reference(item, namespace, assignments, seen) for item in (node.left, node.right)} - {None}
        return sides.pop() if len(sides) == 1 else None
    if isinstance(node, ast.Call):
        value = model_reference(node.func, namespace, assignments, seen)
        if value is not None:
            return value
        if isinstance(node.func, ast.Attribute) and node.func.attr in {"filter", "exclude"}:
            return None  # The arguments are conditions: a subquery in one (`Exists(Visit...)`) is not the rows' model.
        # An app helper that RETURNS a queryset names its own model (`_staff_events(space, actor)` is Events, not the Makerspace
        # it is scoped by); only when its returns name no single model does the argument heuristic below apply.
        helper = resolve_reference(node.func, namespace)
        if inspect.isfunction(helper) and helper.__module__.startswith("apps.") and helper not in seen:
            returned = returned_model(helper, namespace, seen)
            if returned is not None:
                return returned
        # Scoped/get_object_or_404 wrappers carry their queryset as an argument.
        candidates = {model_reference(arg, namespace, assignments, seen) for arg in node.args}
        candidates.discard(None)
        if len(candidates) == 1:
            return candidates.pop()
        helper = resolve_reference(node.func, namespace)
        if not candidates and inspect.isfunction(helper) and helper.__module__.startswith("apps.") and helper not in seen:
            # Querysets also come from `_visible_rows(actor)` and
            # `self.get_queryset()`. Inspect every return; never call the helper.
            return returned_model(helper, namespace, seen)
    return None


def returned_model(helper, namespace, seen=frozenset()):
    from tests.census.adapters.d07_source import source, local_imports, bind_static_assignments
    tree = source(helper)
    local = {**helper.__globals__, **local_imports(helper, tree),
             **{name: namespace[name] for name in ("self", "cls") if name in namespace}}
    bind_static_assignments(tree, local)
    assignments = {target.id: node.value for node in ast.walk(tree) if isinstance(node, ast.Assign)
                   for target in node.targets if isinstance(target, ast.Name)}
    returns = {model_reference(node.value, local, assignments, seen | {helper})
               for node in ast.walk(tree) if isinstance(node, ast.Return) and node.value is not None
               and not (isinstance(node.value, ast.Constant) and node.value.value is None)}
    return returns.pop() if len(returns) == 1 and None not in returns else None


@lru_cache(maxsize=None)
def selector_models(handler, selector, view_cls=None):
    """Follow app helper calls; bind only explicit ORM pk/id lookup arguments."""
    from tests.census.adapters.d07_source import selector_models as discover
    return discover(handler, selector, view_cls)


def field_value(model, field, world, lineage):
    from tests.census.adapters.d07_inputs import sample
    from tests.census.adapters.d07_model_rules import relation_row
    from rest_framework.serializers import ModelSerializer

    if isinstance(field, models.ForeignKey):
        return relation_row(model, field, world, lineage)
    if field.choices:
        return next(value for value, _label in field.flatchoices if value not in (None, ""))
    if field.name == "permissions" and hasattr(model, "permission_vocabulary"):
        return [model.permission_vocabulary[0]]
    if isinstance(field, models.JSONField) and field.validators:
        # A validated JSON document (a colour list, ...) is not guessable from its type: take the first
        # plain candidate the field's own validators accept; none accepting keeps the generic path's error.
        from django.core.exceptions import ValidationError as DjangoValidationError
        try:
            for validator in field.validators:
                validator(field.get_default())
            candidates = ()  # the field's own default is already valid: keep the generic path
        except DjangoValidationError:
            candidates = (["D07"], {"d07": "d07"}, "D07")
        for candidate in candidates:
            try:
                for validator in field.validators:
                    validator(candidate)
            except DjangoValidationError:
                continue
            return candidate
    builder = ModelSerializer()
    kind, options = builder.build_standard_field(field.name, field)
    serializer_field = kind(**options)
    # DRF context-aware validators need source_attrs and parent.instance, which
    # Field.bind establishes. An unbound standalone SlugField cannot validate.
    serializer_field.bind(field.name, builder)
    if serializer_field.read_only:
        # editable=False is a writer-owned value, often a digest/credential.
        # DRF signals omission with SkipField; inventing a value here would
        # turn an absent writer recipe into false construction coverage.
        raise UnsupportedAdapter(f"{model._meta.label}.{field.name}: read-only field needs its real writer")
    if (isinstance(field, (models.CharField, models.TextField))
            and not isinstance(field, (models.EmailField, models.URLField))):
        from rest_framework.exceptions import ValidationError
        candidate = ("d07-" + uuid4().hex[:12])[:field.max_length] if field.max_length else "d07-" + uuid4().hex
        try:
            value = serializer_field.run_validation(candidate)
        except ValidationError:
            value = sample(serializer_field, world, field.name)
        else:
            return value
    else:
        value = sample(serializer_field, world, field.name)
    # Unique integer sequences (staff card numbers) cannot all start at 1.
    if isinstance(field, models.IntegerField) and any(
            isinstance(rule, models.UniqueConstraint) and field.name in rule.fields for rule in model._meta.constraints):
        value = max(value, (model._base_manager.aggregate(value=models.Max(field.name))["value"] or 0) + 1)
    return value


def local_row(model, world, lineage=frozenset()):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    # Real admission, held on the dedicated boundary connection, prevents a
    # writer's assert_write_allowed from retaining an xact lock in test isolation.
    # Exit before HTTP; the census gate-lock guard remains unchanged.
    with boundary_tenant_write(world.space.pk):
        return _local_row(model, world, lineage)


def _local_row(model, world, lineage):
    """Seed required ORM fields and FKs, retaining every model validation/save guard.

    This only constructs a fixture. A valid local command still needs its complete
    serializer validation; workflow state, signed proofs and provider facts are
    never inferred from a successful ORM insert.
    """
    candidates = {row.pk: row for row in world.objects.values() if isinstance(row, model)
                  and model._default_manager.filter(pk=row.pk).exists()}
    if len(candidates) == 1:
        return next(iter(candidates.values()))
    if candidates or model in lineage:
        raise UnsupportedAdapter(f"Seed one unambiguous local {model._meta.label}")
    # Reuse only a DB-unique row bound to this exact tenant, never `.first()`
    # over arbitrary rows or over another space's configuration.
    tenant_field = next((field for field in model._meta.concrete_fields
                         if field.name == "makerspace" and field.is_relation and field.unique), None)
    if tenant_field is not None:
        existing = model._default_manager.filter(makerspace=world.space).get() if (
            model._default_manager.filter(makerspace=world.space).exists()) else None
        if existing is not None:
            world.objects[model._meta.label] = existing
            return existing
    from tests.census.adapters.d07_model_rules import (
        live_card_for, semantic_values, satisfy_constraints, workflow_row)
    held = live_card_for(model, world)
    if held is not None:  # uniq_live_*_card_per_membership: the holder's live card from an earlier probe is THE row
        world.objects[model._meta.label] = held
        return held
    constructed = workflow_row(model, world)
    if constructed is not None:
        from tests.census.adapters.d07_workflow_rows import validate_constructed
        validate_constructed(constructed)
        world.objects[model._meta.label] = constructed
        return constructed
    from tests.census.adapters.d07_json import json_values
    from tests.census.adapters.d01_seed_rows import destination_values
    values = {**semantic_values(model, world), **json_values(model, world), **destination_values(model)}
    cycles, pending = [], []
    for field in model._meta.concrete_fields:
        if field.name in values:
            continue
        if field.name == "makerspace" and isinstance(field, models.ForeignKey):
            values[field.name] = world.space
            continue
        if field.auto_created or field.primary_key or field.has_default() or (field.null and field.blank):
            continue
        if field.null and not field.editable:
            # Derived private indexes are populated by ordinary model.save(),
            # not by fabricated hashes/key generations in the fixture factory.
            continue
        if getattr(field, "auto_now", False) or getattr(field, "auto_now_add", False):
            continue
        if field.blank and not isinstance(field, models.ForeignKey):
            continue
        if (isinstance(field, models.ForeignKey) and field.null
                and field.remote_field.model in lineage | {model}):
            pending.append(field)  # A nullable back-reference into the row being built:
            continue  # the outer construction is that row's companion (d07_companions).
        from tests.census.adapters.d07_companions import closes_cycle
        if closes_cycle(model, field):
            cycles.append(field)
            continue
        try:
            values[field.name] = field_value(model, field, world, lineage | {model})
        except (TypeError, UnsupportedAdapter) as exc:
            raise UnsupportedAdapter(f"{model._meta.label}.{field.name}: semantic fixture required") from exc
    row = model(**values)
    try:
        # A constraint's nullable FK alternative can need a workflow-produced
        # parent. Prepare it before the ordinary domain save transaction.
        satisfy_constraints(row, world, lineage | {model})
        with transaction.atomic():
            from tests.census.adapters.d07_validation import validate_fixture
            validate_fixture(row, deferred=[field.name for field in (*cycles, *pending)])
            row.save()
            from tests.census.adapters.d07_companions import close_cycles, companions
            companions(row, world)
            close_cycles(row, cycles, world, lineage | {model})
            # Deferred track triggers must fail at construction, not after a
            # parameter has apparently passed and poisoned sibling teardowns.
            from django.db import connection
            with connection.cursor() as cursor:
                cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
                cursor.execute("SET CONSTRAINTS ALL DEFERRED")
    except Exception as exc:
        raise UnsupportedAdapter(f"{model._meta.label}: fixture rejected: {type(exc).__name__}: {exc}") from exc
    world.objects[model._meta.label] = row
    return row


def child_bindings(operation, world, bound):
    from tests.census.inventory_census_D07 import PARAM

    if (operation.bare_name, operation.method) == ("admin-audit-verification-detail", "GET") and "run_id" not in bound:  # 1290 sweep: a generic run has no lifecycle state; backend/apps/audit/views_verification.py:142-147
        from apps.audit.verification_runs import request_run  # 1290 sweep: the writer creates both rows; backend/apps/audit/verification_runs.py:187-191
        from apps.tenant_migration.gate_runtime import boundary_tenant_write  # 1290 sweep: the writer needs an admitted tenant; backend/apps/tenant_migration/gate_runtime.py:66-80
        with boundary_tenant_write(world.space.pk):  # 1290 sweep: admit this local fixture write before dispatch; backend/apps/tenant_migration/gate_runtime.py:66-80
            run, _ = request_run(world.actor, world.space.pk, {})  # 1290 sweep: seed the initial QUEUED event; backend/apps/audit/verification_runs.py:169-191
        world.objects[run._meta.label] = run  # 1290 sweep: retain the run produced by the writer; backend/apps/audit/verification_runs.py:187-194
        bound["run_id"] = run.pk  # 1290 sweep: bind the initialized run; backend/apps/audit/views_verification.py:142-147

    action = getattr(operation.callback, "actions", {}).get(operation.method.lower(), operation.method.lower())
    handler = getattr(operation.cls, action)
    for converter, name in PARAM.findall(operation.path):
        if name in bound or name in {"makerspace_id", "makerspace_pk", "makerspace_slug", "space_slug"}:
            continue
        from tests.census.adapters.d07_source import mounted_view
        view = mounted_view(operation)
        candidates = selector_models(handler, name, view)
        named = world.objects.get(name.removesuffix("_id"))
        if (len(candidates) == 1 and named is not None and isinstance(named, next(iter(candidates)))
                and type(named)._default_manager.filter(pk=named.pk).exists()):
            # D02's explicit per-family world row (the reviewed round/help/assignment the home control
            # needs) outranks "the one row of that model": several such rows are ambiguous by design.
            bound[name] = named.slug if converter == "slug" else named.pk
            continue
        if len(candidates) == 1:
            row = local_row(next(iter(candidates)), world)
            bound[name] = row.slug if converter == "slug" else row.pk
            continue
        # Reuse D02's explicit named world rows when source inspection cannot
        # follow a selector. The HOME success control still has to prove them.
        row = world.objects.get(name.removesuffix("_id"))
        if row is not None and (not candidates or type(row) in candidates):
            bound[name] = row.slug if converter == "slug" else row.pk
            continue
        value, detail = (None, "") if candidates else derived_binding(handler, name, view, converter, world)
        if value is None:
            raise UnsupportedAdapter(
                f"{operation.key}: {name} needs a model/protocol binding ({len(candidates)} models{detail})")
        bound[name] = value
    return bound


def derived_binding(handler, name, view, converter, world):
    """A field lookup (slot=, public_id=, sponsor_id=) or the code's finite vocabulary."""
    from tests.census.adapters.d07_selectors import selector_fields, vocabulary_value

    fields = selector_fields(handler, name, view)
    if len(fields) == 1:
        model, attribute = next(iter(fields))
        value = getattr(local_row(model, world), attribute)
        if value not in (None, ""):
            return value, ""
    elif fields:
        # Several lookups: a semantic adapter must choose.
        return None, ", field lookups " + ", ".join(sorted(f"{m._meta.label}.{a}" for m, a in fields))
    # An empty optional key (CardDesign.card_role) or no ORM lookup at all:
    # the code's own finite vocabulary (`role != ATTENDEE`, SPECS.get(key)).
    value = vocabulary_value(handler, name, view, converter)
    return value, "" if value is not None else ", no field lookup or finite vocabulary"

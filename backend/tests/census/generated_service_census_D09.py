"""D09 service-effect plans: the persistence contract of mounts that write through service functions.

compile_plan() falls through to service_plan() only for the exact "DTO needs one source-proven ORM create
model" gap. The plan is re-derived from the live view source on every collection: the input serializer,
the principal shape, the RBAC actions/gates, the success status, and - for the declared effect - that
the model class and every audit literal really occur in the owning call graph. Execution
(generated_service_http_census_D09) then proves the table set from snapshots; nothing is read from HTTP.
"""
import ast
import inspect
import re
from dataclasses import dataclass
from importlib import import_module

from django.apps import apps
from rest_framework import serializers as s

from tests.census.generated_service_effects_census_D09 import EFFECTS, Effect
from tests.census.generated_source_census_D11 import SourceGap

GAP = "DTO needs one source-proven ORM create model"


@dataclass(frozen=True)
class ServicePlan:
    family: str
    schema: object
    effect: Effect
    principal: object
    actions: tuple
    gates: tuple
    status: int


def _function(dotted):
    module, _, name = dotted.rpartition(".")
    return getattr(import_module(module), name)


def _source(function):
    try:
        return inspect.getsource(inspect.unwrap(function))
    except (OSError, TypeError) as error:
        raise SourceGap(f"{function}: inspectable service source required") from error


def _constant_used(gate, modules, text):
    """The gate literal is a module constant (NAME = "gate") of an owning module and NAME occurs in the owning graph."""
    pattern = re.compile(r"^(\w+)\s*=\s*[\"']" + re.escape(gate) + r"[\"']\s*$", re.M)
    for module_text in modules:
        found = pattern.search(module_text)
        if found and re.search(r"(?<![A-Za-z0-9_])" + found.group(1) + r"(?![A-Za-z0-9_])", text):
            return True
    return False


def _leaf_constant_used(prefix, leaf, modules, text):
    """A module constant NAME = "<leaf>" is the argument of a switch helper call that builds f"<prefix>.{key}"."""
    if not prefix or f'f"{prefix}.{{' not in text:
        return False
    if re.search(r"staff_space\([^()]*[\"']" + re.escape(leaf) + r"[\"']", text):
        return True  # staff_space(actor, space_id, "<leaf>", action): the literal leaf in the switch helper's own argument list
    for module_text in modules:
        for found in re.finditer(r"^(\w+)\s*=\s*[\"']" + re.escape(leaf) + r"[\"']\s*$", module_text, re.M):
            if re.search(r"(require_membership_feature|staff_space|_space)\([^()]*(?<![A-Za-z0-9_])" + found.group(1) + r"\s*[,)]", text):
                return True
    return False


def declared_bodyless(operation):
    effect = EFFECTS.get(f"{operation.view_key}|{operation.method}")
    return bool(effect and effect.bodyless)


def declared_projection(operation):
    """A reviewed projection (custom save / lifecycle / serializer built inside the graph) routes the mount to the
    service path BEFORE the model-plan builder, whose blanket refusal for those shapes is exactly what the declaration
    re-derives below. No declaration, or an empty one, changes nothing."""
    effect = EFFECTS.get(f"{operation.view_key}|{operation.method}")
    return bool(effect and (effect.custom_save or effect.lifecycle or effect.serializer_ctor))


def prove_projections(operation, effect, schema, calls, who):
    """Re-read every declared projection from the live code; a stale or wrong claim refuses with its own fact."""
    from django.db import models

    from tests.census.generated_contracts_census_D11 import required
    from tests.census.generated_source_census_D11 import keyword, reference

    for label in effect.custom_save:
        required(apps.get_model(label).save is not models.Model.save,
                 f"{operation.key}: {label} declares a custom save projection but does not override save()")
    for label in effect.lifecycle:
        model = apps.get_model(label)
        required(any(field.name in {"state", "status"} and field.choices for field in model._meta.concrete_fields),
                 f"{operation.key}: {label} declares a lifecycle projection but has no state/status choice field")
        required(bool(effect.sources), f"{operation.key}: a lifecycle projection must name its owning workflow in `sources`")
    if effect.serializer_ctor:
        required(schema is not None and inspect.isclass(schema) and issubclass(schema, s.Serializer),
                 f"{operation.key}: serializer_ctor needs one concrete request serializer")
        built = [site for site, _target, local in calls if isinstance(site.node, ast.Call)
                 and reference(site.node.func, local) is schema and keyword(site, "data") is not None]
        required(len(built) == 1,
                 f"{operation.key}: serializer_ctor declared but the graph builds the request serializer {len(built)} times")
    required(not effect.public or who.kind == "public",
             f"{operation.key}: public declared but the source principal is {who.kind}")


def plan_staff(who):
    return who.kind == "staff"


def is_service_gap(error):
    return GAP in str(error)


def service_plan(operation, who, view, inspector, calls, actions, gates):
    from tests.census.adapters.d10_factory import input_serializer
    from tests.census.generated_contracts_census_D11 import required

    effect = EFFECTS.get(f"{operation.view_key}|{operation.method}")
    required(effect is not None, f"{operation.key}: service-backed write has no reviewed service-effect declaration")
    required(operation.method != "DELETE", f"{operation.key}: deletion has no field body (decision 581)")
    if effect.bodyless:
        # Bodiless shape: the schema must declare NO request and no function in the owning graph may read the body.
        schema = None
        required(inspector.get_request_serializer() is None, f"{operation.key}: bodyless declaration but a request schema is declared")
    else:
        schema = input_serializer(view, operation.callback, operation.method, operation.path, operation.name)
        required(inspect.isclass(schema) and issubclass(schema, s.Serializer),
                 f"{operation.key}: input schema is not one concrete Serializer")
    declared = {int(code) for code in (inspector.get_response_serializers() or {}) if str(code).isdigit()
                and 200 <= int(code) < 300}
    expected = {effect.status}
    if effect.replay_status is not None:
        expected.add(effect.replay_status)
    required(declared == expected, f"{operation.key}: declared OpenAPI success {sorted(declared)} != {sorted(expected)}")
    prove_projections(operation, effect, schema, calls, who)
    text = "\n".join([*(_source(site.function) for site in {id(c[0].function): c[0] for c in calls}.values()),
                      *(_source(_function(name)) for name in effect.sources), _source(schema) if schema else "",
                      *(_source(apps.get_model(label).save) for label in effect.custom_save)])
    required(not effect.bodyless or not re.search(r"request\.(data|POST|body|FILES)", text),
             f"{operation.key}: bodyless declaration but the owning graph reads the request body")
    for label in (*effect.custom_save, *effect.lifecycle):
        required(apps.get_model(label).__name__ in text, f"{operation.key}: projected model {label} is never named by the owning service graph")
    for label in effect.tables:
        name = apps.get_model(label).__name__
        required(name in text, f"{operation.key}: {label} is never named by the owning service graph")
    modules = [inspect.getsource(import_module(site.function.__module__)) for site in {id(c[0].function): c[0] for c in calls}.values()]
    if gates is None:
        gates = tuple(sorted(effect.gates))
    for gate in gates:
        prefix, _, leaf = gate.rpartition(".")
        # The one non-literal spelling: the exact helper call that builds f"<prefix>.{key}" from this very leaf.
        templated = bool(prefix) and f'f"{prefix}.{{' in text and re.search(
            r"(require_membership_feature|_space)\([^()]*[\"']" + re.escape(leaf) + r"[\"']\s*\)", text) is not None
        named = _constant_used(gate, modules, text) or _leaf_constant_used(prefix, leaf, modules, text)
        required(f'"{gate}"' in text or f"'{gate}'" in text or templated or named,
                 f"{operation.key}: gate {gate} never appears in the owning graph")
    if plan_staff(who):
        from apps.accounts import rbac
        required(bool(effect.actions), f"{operation.key}: staff service mount needs reviewed RBAC actions")
        for action in effect.actions:
            required(action in rbac.ALL_ACTIONS, f"{operation.key}: unregistered RBAC action {action}")
            const = action.upper()
            required(any(re.search(r"(?<![A-Za-z0-9_])Action\." + const + r"(?![A-Za-z0-9_])", chunk) for chunk in (text, *modules)),
                     f"{operation.key}: RBAC action {action} never appears in the owning graph")
        actions = tuple(effect.actions)
    for action in effect.audit:
        required(f'"{action}"' in text or f"'{action}'" in text,
                 f"{operation.key}: audit action {action} never appears in the owning service graph")
    for label, fields in effect.rows.items():
        required(label in effect.tables, f"{operation.key}: row check names an undeclared table {label}")
        model = apps.get_model(label)
        for name in fields:
            model._meta.get_field(name)
    return ServicePlan("service", schema, effect, who, actions, gates, effect.status)

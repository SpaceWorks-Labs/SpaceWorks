"""D09 persistence bridge; preserve all D11 proof requirements, compare by identity.

Only orchestration/authority functions are scoped here so D09 can repair callable
inspection without mutating D11. Model/dispatch/mutation/source primitives remain
shared; exact source parity tests guard this deliberately narrow duplication.
"""
import ast
from dataclasses import dataclass

from tests.census.generated_contracts_census_D11 import Plan, model_schema, required, roots_for
from tests.census.generated_source_census_D09 import graph
from tests.census.generated_reviews_census_D09 import literal, negative_feature
from tests.census.generated_source_census_D11 import SourceGap, keyword, reference, unconditional


@dataclass(frozen=True)
class D09Plan(Plan):
    principal: object = None


def authority(calls, staff=True):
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
            shaped, predicate_gate = negative_feature(site, predicate, local, feature_enabled, reference)
            required(shaped, f"{site.location}: feature refusal needs its explicit negative feature_enabled predicate")
            gate = literal(site, site.node.args[0], local)
            required(gate in FEATURES and predicate_gate == gate,
                     f"{site.location}: feature predicate/refusal key binding is unresolved")
            gates.add(gate)
    # Non-staff routes carry their reviewed principal shape instead of an RBAC action; gates stay optional there
    # because an ungated member route has none to prove (prove_gates then has nothing to toggle).
    required(actions or not staff, "No source-proven RBAC action; identity/subject/setting authority needs its own constructor")
    required(gates or not staff, "No explicit registered module/capability gate proven in the owning helper graph")
    return tuple(sorted(actions)), tuple(sorted(gates))


def compile_plan(operation):
    from apps.audit.services import record
    from tests.census.adapters.d09_schema import schema_view

    cls = getattr(operation.callback, "cls", None)
    required(cls is not None, f"{operation.key}: admitted Django form/protocol, CSRF and mutation oracle required")
    from tests.census.generated_principals_census_D09 import principal as derive_principal
    from tests.census.generated_reviews_census_D09 import implementation as handler_of
    handler = getattr(cls, operation.method.lower(), None)
    required(callable(handler), f"{operation.key}: declared HTTP handler source required")
    who = derive_principal(operation, cls, handler_of(handler))
    required(not getattr(operation.callback, "initkwargs", {}),
             f"{operation.key}: mounted constructor branches need an explicit source projection")
    roots, verb = roots_for(operation)
    view, inspector = schema_view(operation)
    calls = graph(roots, cls)
    from tests.census.generated_service_census_D09 import (
        GAP, declared_bodyless, declared_projection, is_service_gap, service_plan)
    try:
        if declared_bodyless(operation) or declared_projection(operation):
            raise SourceGap(GAP)
        schema, model = model_schema(operation, view, inspector, calls)
    except SourceGap as gap:
        if not is_service_gap(gap):
            raise
        # Service-backed write: only the reviewed service-effect declaration (re-derived below) can credit it.
        try:
            actions, gates = authority(calls, staff=who.kind == "staff")
        except SourceGap:
            from tests.census.generated_service_effects_census_D09 import EFFECTS
            effect = EFFECTS.get(f"{operation.view_key}|{operation.method}")
            if who.kind == "staff" and not (effect and effect.actions):
                raise
            actions, gates = (), None  # compound member gate shape: the reviewed declaration supplies it
        return service_plan(operation, who, view, inspector, calls, actions, gates)
    validators = [getattr(schema, name) for name in dir(schema)
                  if (name == "validate" or name.startswith("validate_"))
                  and getattr(getattr(schema, name), "__module__", "").startswith("apps.")]
    if validators:
        calls += graph(validators, schema)
    actions, gates = authority(calls, staff=who.kind == "staff")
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
    return D09Plan("model_" + mode, schema, model, status, action, actions, gates, mutation, target.id,
                   roots, partial, constructor, singleton, who)


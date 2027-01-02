"""Unhashable validators remain visible without changing authority/effect rules."""
import ast
import inspect
from types import SimpleNamespace

import pytest
from django.core.validators import EmailValidator

from tests.census import generated_contracts_census_D11 as shared_contracts
from tests.census import generated_source_census_D11 as shared_source
from tests.census import generated_persistence_census_D09 as local_contracts
from tests.census import generated_source_census_D09 as local_source
from tests.census.generated_execution_census_D09 import source_inventory
from tests.census.input_inventory_census_D09 import operations

pytestmark = pytest.mark.area_api_contract
EMAIL = EmailValidator()
REVIEWED_GRAPH_DIFFS = (
    ("""        if function in lineage:
            raise SourceGap(f"{function.__qualname__}: recursive owning helper needs a finite invocation proof")
        if visited == 96:
            raise SourceGap(f"{cls.__module__}.{cls.__name__}: owning helper graph exceeds 96 functions")
""", """        if function in lineage:
            if not finite_recursion(function):
                raise SourceGap(f"{function.__qualname__}: recursive owning helper needs a finite invocation proof")
            continue  # reviewed finite recursion: the outer invocation already recorded every site
        if visited >= graph_bound(cls):
            raise SourceGap(f"{cls.__module__}.{cls.__name__}: owning helper graph exceeds {graph_bound(cls)} functions")
"""),
)
REVIEWED_AUTHORITY_DIFFS = (
    ("""            required(isinstance(predicate, ast.UnaryOp) and isinstance(predicate.op, ast.Not)
                     and isinstance(predicate.operand, ast.Call) and reference(predicate.operand.func, local) is feature_enabled,
                     f"{site.location}: feature refusal needs its explicit negative feature_enabled predicate")
            gate = literal(site, site.node.args[0], local)
            required(gate in FEATURES and len(predicate.operand.args) >= 2
                     and literal(site, predicate.operand.args[1], local) == gate,
                     f"{site.location}: feature predicate/refusal key binding is unresolved")
""", """            shaped, predicate_gate = negative_feature(site, predicate, local, feature_enabled, reference)
            required(shaped, f"{site.location}: feature refusal needs its explicit negative feature_enabled predicate")
            gate = literal(site, site.node.args[0], local)
            required(gate in FEATURES and predicate_gate == gate,
                     f"{site.location}: feature predicate/refusal key binding is unresolved")
"""),
)

REVIEWED_AUTHORITY_DIFFS += (
    ("def authority(calls):", "def authority(calls, staff=True):"),
    ("""    required(actions, "No source-proven RBAC action; identity/subject/setting authority needs its own constructor")
    required(gates, "No explicit registered module/capability gate proven in the owning helper graph")
""", """    # Non-staff routes carry their reviewed principal shape instead of an RBAC action; gates stay optional there
    # because an ungated member route has none to prove (prove_gates then has nothing to toggle).
    required(actions or not staff, "No source-proven RBAC action; identity/subject/setting authority needs its own constructor")
    required(gates or not staff, "No explicit registered module/capability gate proven in the owning helper graph")
"""),
)
# Reviewed divergences of the D09 compile_plan (service-effect mounts and derived principals); every other proof check
# in the upstream D11 compile_plan is preserved byte for byte.
REVIEWED_PLAN_DIFFS = (
    ("    from apps.admin_api.permissions import IsActiveStaff\n", ""),
    ("""    required(IsActiveStaff in cls.permission_classes, f"{operation.key}: nonstaff/identity proof constructor required")
""", """    from tests.census.generated_principals_census_D09 import principal as derive_principal
    from tests.census.generated_reviews_census_D09 import implementation as handler_of
    handler = getattr(cls, operation.method.lower(), None)
    required(callable(handler), f"{operation.key}: declared HTTP handler source required")
    who = derive_principal(operation, cls, handler_of(handler))
"""),
    ("""    schema, model = model_schema(operation, view, inspector, calls)
""", """    from tests.census.generated_service_census_D09 import (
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
"""),
    ("    actions, gates = authority(calls)\n", "    actions, gates = authority(calls, staff=who.kind == \"staff\")\n"),
    ("""    return Plan("model_" + mode, schema, model, status, action, actions, gates, mutation, target.id,
                roots, partial, constructor, singleton)
""", """    return D09Plan("model_" + mode, schema, model, status, action, actions, gates, mutation, target.id,
                   roots, partial, constructor, singleton, who)
"""),
)


class EqualityTrap:
    __hash__ = None

    def __eq__(self, other):
        raise AssertionError("Source inspection must compare callable identities")

    def __call__(self, value):
        raise AssertionError("Source inspection must not execute validators")


TRAP = EqualityTrap()


def validator_root(value):
    EMAIL(value)
    TRAP(value)


def test_unhashable_and_equality_overloaded_calls_are_retained_without_execution():
    calls = local_source.graph((validator_root,), SimpleNamespace)
    assert [target for _site, target, _local in calls] == [EMAIL, TRAP]
    # There is no authority in this root. It must still fail the authority
    # obligation rather than mistake a validator for a known function port.
    with pytest.raises(shared_source.SourceGap, match="No source-proven RBAC action"):
        local_contracts.authority(calls)


@pytest.mark.parametrize("name", ["graph", "authority", "compile_plan"])
def test_scoped_bridge_preserves_every_shared_proof_check_except_identity_membership(name):
    upstream = getattr(shared_source if name == "graph" else shared_contracts, name)
    local = getattr(local_source if name == "graph" else local_contracts, name)
    expected = inspect.getsource(upstream)
    expected = expected.replace(
        "leaves = {record, require_action, require_module, require_module_locked, require_feature}",
        "leaves = (record, require_action, require_module, require_module_locked, require_feature)")
    expected = expected.replace("if target in leaves:", "if any(target is port for port in leaves):")
    expected = expected.replace("if target in {require_action, rbac.can}:",
                                "if any(target is port for port in (require_action, rbac.can)):")
    expected = expected.replace("if target in {require_module, require_module_locked, require_feature}:",
                                "if any(target is port for port in (require_module, require_module_locked, require_feature)):")
    if name == "graph":
        # The two reviewed divergences (decision 670): a reviewed finite-recursion proof and a per-owner reviewed bound.
        for old, new in REVIEWED_GRAPH_DIFFS:
            assert old in expected, "upstream traversal changed: re-review the D09 graph divergence"
            expected = expected.replace(old, new)
    if name == "authority":
        # Reviewed divergence (round 2): the negative feature predicate may go through a reviewed `and` wrapper.
        for old, new in REVIEWED_AUTHORITY_DIFFS:
            assert old in expected, "upstream authority changed: re-review the D09 negative-feature divergence"
            expected = expected.replace(old, new)
    if name == "compile_plan":
        # Reviewed divergence: service-effect mounts and the derived principal replace the IsActiveStaff-only check.
        for old, new in REVIEWED_PLAN_DIFFS:
            assert old in expected, "upstream compile_plan changed: re-review the D09 plan divergence"
            expected = expected.replace(old, new)
    assert ast.dump(ast.parse(inspect.getsource(local))) == ast.dump(ast.parse(expected))


def test_logged_member_import_mount_has_a_named_fact_without_a_discovery_crash():
    selected = tuple(op for op in operations() if op.view_key ==
                     "apps.admin_api.views_membership_erasure_import.MemberImportPreviewView")
    assert selected
    plans, gaps = source_inventory(selected)
    assert set(plans) | set(gaps) == {op.key for op in selected}
    assert all("discovery_error" not in gap and gap["missing_fact"].strip() for gap in gaps.values())
    # Multipart preview has no persistence effect and earns no HTTP credit.
    assert plans == {}

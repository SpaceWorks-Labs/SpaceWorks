"""CX9 C6 cell 205 (analytics): DDL never destroys external dependents, readers stay tenant-scoped, money per currency.

* DDL census (drift-guarded, AST over ``apps/analytics``): every SQL statement that DROPs is pinned with
  the guard that precedes it; no DROP or REVOKE in analytics may use CASCADE except the REVOKE on a
  view this code has just created (its ACL is replaced, nothing else depends on it yet); the
  pre-migrate hook ``drop_view_schemas`` performs no DDL at all.
* Behaviour of the guards (refuse before the first DROP, keep ACLs/owners, retain views across
  migrate, provisioning functions not executable by PUBLIC), tenant-scoped reader rows and
  never-merged currencies: cited exact proofs.
"""
import ast
from pathlib import Path

import pytest

from tests.census.cited_proofs_cx9_recon import assert_cited

pytestmark = [pytest.mark.area_analytics]
ANALYTICS = Path(__file__).resolve().parents[2] / "apps" / "analytics"
DROPS = {  # file::function -> the guard that runs before the DROP
    "migration_views.py::suspend": "Whole dependency closure captured, re-checked under locks, populated snapshots "
                                   "and ACL/rule/trigger states refused before the first DROP ... RESTRICT.",
    "db_functions.py::<module>": "DROP ROLE inside the SECURITY DEFINER login-retirement function; only its own tagged login.",
}
# REVOKE ... CASCADE only withdraws grant-option chains on the one view being (re)created; it never drops objects.
CASCADE_ALLOWED = {"db_ddl.py::create_view": "Fresh view in the same call: replaces its ACL before the first grant.",
                   "migration_acl.py::restore": "Restores the captured ACL on the view just recreated by suspend/restore."}
CITED = (
    ("tests/analytics/test_money_upgrade_refusals.py::test_dependent_function_refuses_before_any_destructive_ddl", ()),
    ("tests/analytics/test_money_upgrade_refusals.py::test_nonstandard_view_object_state_refuses_before_drop", ()),
    ("tests/analytics/test_money_upgrade_refusals.py::test_populated_materialized_snapshots_refuse_before_drop_with_unchanged_data", ()),
    ("tests/analytics/test_money_upgrade_refusals.py::test_unaffected_view_and_schema_identity_survive_suspend_restore", ()),
    ("tests/analytics_l25/test_sync.py::test_pre_migrate_retains_views_for_empty_and_real_plans", ()),
    ("tests/analytics_l25/test_sync.py::test_the_provisioning_functions_are_not_executable_by_public", ()),
    ("tests/analytics_l25/test_sync.py::test_every_installed_view_exists_in_both_schemas_with_the_right_owner", ()),
    ("tests/analytics/test_cross_audit_analytics_cx9_wp6.py::test_analytics_summary_off_on_keeps_the_same_connection_and_no_credentials_or_ddl", ()),
    ("tests/analytics/test_hi_contracts_m1f2.py::test_aggregate_rows_preserve_tenant_ids", ()),
    ("tests/analytics/test_ab_contract_m1f2.py::test_preview_fields_are_allowlisted_and_other_tenant_does_not_appear", ()),
    ("tests/analytics/test_hi_contracts_m1f2.py::test_manager_can_read_but_other_roles_and_tenants_cannot", ()),
    ("tests/analytics/test_ab_contract_m1f2.py::test_organization_consumption_never_merges_units_or_currencies", ()),
    ("tests/analytics/test_fg_contract_m1f2.py::test_org_growth_counts_memberships_and_cash_never_merges_currency_or_method", ()),
    ("tests/analytics/test_ab_movements_m1f2.py::test_procurement_lead_histogram_and_unknown_currency_cannot_merge_purchases", ()),
    ("tests/analytics/test_de_events_m1f2.py::test_organization_revenue_keeps_currency_and_feedback_keeps_question_scale", ()),
)


def _sql_sites():
    """(file::function, statement text) for every string literal that begins a DROP/REVOKE statement."""
    sites = []
    for path in sorted(ANALYTICS.rglob("*.py")):
        rel = path.relative_to(ANALYTICS).as_posix()
        if "migrations/" in rel:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))

        def visit(node, owner):
            for child in ast.iter_child_nodes(node):
                if isinstance(child, ast.Expr) and isinstance(child.value, ast.Constant):
                    continue  # docstrings and bare strings are prose, not SQL
                name = owner
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    name = child.name
                if isinstance(child, (ast.Constant, ast.JoinedStr)):
                    text = child.value if isinstance(child, ast.Constant) else "".join(
                        part.value for part in child.values if isinstance(part, ast.Constant))
                    if isinstance(text, str) and any(word in text.upper() for word in ("DROP ", "REVOKE ")):
                        sites.append((f"{rel}::{name}", text))
                visit(child, name)
        visit(tree, "<module>")
    return sites


def test_every_analytics_drop_is_pinned_and_guarded_and_nothing_cascades():
    sites = _sql_sites()
    drops = {site for site, text in sites
             if any(line.strip().upper().startswith("DROP ") or "('DROP " in line.upper() for line in text.splitlines())}
    assert drops == set(DROPS), sorted(drops)
    cascades = {site for site, text in sites if "CASCADE" in text.upper()}
    assert cascades <= set(CASCADE_ALLOWED), sorted(cascades)


def test_the_pre_migrate_hook_performs_no_ddl():
    tree = ast.parse((ANALYTICS / "db_ddl.py").read_text(encoding="utf-8"))
    hook = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "drop_view_schemas")
    statements = [node for node in hook.body if not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant))]
    assert statements == [], "drop_view_schemas must stay a no-op: dropping here precedes dependency capture"


def test_guards_tenant_scope_and_currency_rules_are_cited():
    for citation, oracles in CITED:
        assert_cited(citation, *oracles)

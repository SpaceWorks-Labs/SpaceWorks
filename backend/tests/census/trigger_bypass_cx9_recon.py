"""Every place the backend switches an append-only/immutability trigger off (CX9 C6 cells 219, 291).

Immutable rows (audit, evidence, scans, receipts, ledgers, history) are protected by BEFORE
UPDATE/DELETE triggers. Three mechanisms bypass them: ``SET LOCAL app.allow_immutable_delete = 'on'``
(or ``set_config(... 'on', true)``), ``session_replication_role = 'replica'`` and ``ALTER TABLE ...
DISABLE TRIGGER``. ``SITES`` pins every function that ENABLES one of them with the decided reason;
``discover`` finds them from source so a new bypass fails the census until it is reviewed.
Reading the GUC (``current_setting``) does not enable anything and is not a site.
"""
import ast
import re
from pathlib import Path

APPS = Path(__file__).resolve().parents[2] / "apps"
ENABLING = re.compile(r"allow_immutable_delete\s*=\s*'on'|set_config\('app\.allow_immutable_delete',\s*('on'|%s)"
                      r"|session_replication_role\s*=\s*'replica'|DISABLE TRIGGER", re.IGNORECASE)
PURGE = "Authorized tenant/module purge: removes the whole retained scope, never rewrites a kept row."
SITES = {
    "makerspaces/lifecycle_purge_graph.py::_delete_object_graph": PURGE,
    "makerspaces/module_purge.py::purge_delete_context": PURGE,
    "events/website_revisions.py::prune_history_locked": (
        "Page-locked retention deletes bounded old revisions, preserves the latest 20 and both live snapshots, "
        "restores the trigger setting, and audits the exact deleted IDs."
    ),
    "integrations/messaging/purge.py::consent_purge": PURGE,
    "backup/main_projection.py::_apply_projection_scope": "Deployment restore projects a verified archive into the replaced scope.",
    "backup/space_restore_apply.py::apply_space_restore": "One-space restore replaces the space's rows with the archive's exact rows.",
    "tenant_migration/tenant_dump_builder.py::build_tenant_dump": "Source dump builder works on its scratch copy, never the live tenant.",
    "tenant_migration/cloud_portable.py::prepare_source_restore": "Data-only source capture into the empty restore target.",
    "organizations/services_governance.py::delete_organization": "Organization deletion releases its own governance history (recent proof, cell 167).",
}


def discover():
    found = set()
    for path in sorted(APPS.rglob("*.py")):
        rel = path.relative_to(APPS).as_posix()
        if "/migrations/" in rel:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                literals = [n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
                if any(ENABLING.search(text) for text in literals):
                    if not any(ENABLING.search(n.value) for child in ast.walk(node) if child is not node
                               and isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
                               for n in ast.walk(child) if isinstance(n, ast.Constant) and isinstance(n.value, str)):
                        found.add(f"{rel}::{node.name}")
    return found

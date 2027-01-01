"""Code that decides something from a file or module NAME goes blind, without an error, when the file moves.

Every such condition is counted here, per file, with the reason it is safe. A new one is red until it is
entered with a reason: ask what it selects once a file is renamed or moved into a folder. Census files are
left out (their ledgers are renewed on their own). Needs no database.
"""
import ast
import re
from pathlib import Path, PurePosixPath

try:  # after the file layout move, a file is listed under the name it had before it
    from tests.layout_files import flat_path
except ImportError:
    flat_path = PurePosixPath

BACKEND = Path(__file__).resolve().parents[1]
SCOPE = ("apps", "config", "scripts", "tests")
SKIPPED = {"census", "migrations", "__pycache__", "site-packages", ".bk_e_render_deps"}
# The move's own helpers read file names; that is their whole job.
HELPERS = {"tests/layout_files.py", "apps/core/layout.py"}
NAME_READERS = {"stem", "co_filename", "flat_stem", "flat_path"}
# A text that names a layer file or module, flat or in its layer folder: "views", "services_x", "apps.x.tasks.y".
LAYER_TEXT = re.compile(r"(?:^|[./])(?:views|serializers|services|admin|tasks|urls|models)(?:[_./][a-z0-9_]+)*(?:\.py|\.)?$")
NAME_LIKE = re.compile(r"path|module|stem|rel|file|source|__name__|\.name\b|parts")


def _decides_by_name(node):
    """A comparison or prefix test that reads a file's name, or compares a path or module with a layer name."""
    if isinstance(node, ast.Compare):
        if not isinstance(node.ops[0], (ast.In, ast.NotIn, ast.Eq, ast.NotEq)):
            return False
    elif not (isinstance(node, ast.Call) and getattr(node.func, "attr", "") in {"startswith", "endswith"}):
        return False
    parts = list(ast.walk(node))
    if any(isinstance(n, ast.Attribute) and n.attr == "name" and getattr(n.value, "attr", "") == "parent" for n in parts):
        return False  # a folder's name, not a file's
    if any(getattr(n, "attr", getattr(n, "id", "")) in NAME_READERS for n in parts):
        return True
    texts = [n.value for n in parts if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    others = " ".join(ast.unparse(n) for n in parts if isinstance(n, (ast.Name, ast.Attribute)))
    return any(LAYER_TEXT.search(x) and not x.startswith(("/", "api/")) and not x.endswith(".html") for x in texts) and bool(NAME_LIKE.search(others))


def _found():
    counts = {}
    for folder in SCOPE:
        for path in (BACKEND / folder).rglob("*.py"):
            relative = path.relative_to(BACKEND)
            if SKIPPED & set(relative.parts) or relative.as_posix() in HELPERS or path == Path(__file__).resolve():
                continue
            tree = ast.parse(path.read_text(encoding="utf-8-sig"))
            count = sum(_decides_by_name(node) for node in ast.walk(tree))
            if count:
                counts[flat_path(relative.as_posix()).as_posix()] = count
    return counts


# file -> (number of such conditions, why a renamed or moved file cannot slip past them)
KNOWN = {
    "tests/audit/test_verification_task_outcomes.py": (1, "compares a task name, which is pinned and does not change with the move"),
    "tests/tenant_migration/test_source_gate_task_locks.py": (1, "compares a task name, which is pinned and does not change with the move"),
    "tests/test_platform_scheduler.py": (1, "compares a task name, which is pinned and does not change with the move"),
    "apps/events/services_preflight.py": (11, "the events fence tables; test_path_pins_exist fails when a name there names no module"),
    "apps/hardware_requests/after_commit_refusal.py": (1, "not about a source file of this repository: Django's own files in a traceback"),
    "apps/operations/printable_fonts.py": (1, "not about a source file of this repository: a font file name"),
    "apps/tenant_migration/audit_reference_calls.py": (1, "not about a source file of this repository: an imported alias called services"),
    "apps/tenant_migration/source_gate_guards.py": (2, "source gate: which files are checked; test_move_resolution pins the routed view files"),
    "apps/tenant_migration/source_gate_http_guards.py": (4, "source gate: which files are checked; test_move_resolution pins the routed view files"),
    "apps/tenant_migration/source_gate_object_guards.py": (3, "source gate: a lost view, admin or tasks file leaves its calls unguarded and the guard raises"),
    "scripts/check_i18n_literals.py": (1, "skips admin files; the move rewrites it to the flat name, so the same files are skipped"),
    "tests/admin_api/staff_name_walk.py": (2, "skips admin files by flat name; the move rewrites it"),
    "tests/admin_api/test_console_census_cx9_wp1r3d.py": (1, "app prefix admin_api, which the move does not rename"),
    "tests/devices/test_shared_write_routes.py": (2, "'.models' is in both models_x and models.x"),
    "tests/docs/test_docs_name_real_things.py": (1, "skips __init__ only, which keeps its name"),
    "tests/event_reimbursements/test_own_steps_b22.py": (1, "compares listed names; a stale one fails the test"),
    "tests/events/admission_policies_r37_cx11a.py": (5, "compares a module name with listed modules; a stale name makes the test itself fail"),
    "tests/events/authority_policies_r36_cx11a.py": (1, "compares a module name with listed modules; a stale name makes the test itself fail"),
    "tests/events/programme/integration/test_admission_maintenance_conditions_ca.py": (2, "logger name of a tasks module; a stale name leaves the list empty and the test fails"),
    "tests/events/programme/judging/test_model_manifest.py": (1, "leaves out the base models file; the move rewrites it to the flat name"),
    "tests/events/test_asset_commands_cx11a_a4.py": (1, "not about a source file of this repository: a route name stem"),
    "tests/events/test_key_preparation_structure_r16_cx11a.py": (4, "compares a module name with listed modules; a stale name makes the test itself fail"),
    "tests/events/test_runtime_entries_r39_cx11a.py": (1, "two helper files outside the layers, never renamed"),
    "tests/flows/route_enum.py": (1, "not about a source file of this repository: third party module prefixes"),
    "tests/flows/test_sweep_mirror_bookings_gmach.py": (1, "not about a source file of this repository: route name prefixes"),
    "tests/hardware_requests/personal_refusal_scan.py": (1, "'views' is in the path of views_x.py and of views/x.py"),
    "tests/hardware_requests/test_direct_routes_cx11b_g4.py": (1, "not about a source file of this repository: row values"),
    "tests/integrations/test_line_messages_02_boundaries.py": (1, "'.views' is in both views_x and views.x"),
    "tests/inventory/qr_census_support_cx9_wp1r3c.py": (3, "compares a module name with listed modules; a stale name makes the test itself fail"),
    "tests/inventory/test_import_workers_cx9_wp1r3d.py": (2, "app prefix admin_api, which the move does not rename"),
    "tests/l3_local/test_guest_pass_wallet_223.py": (1, "not about a source file of this repository: a pass file name"),
    "tests/lock_join_scan.py": (1, "not about a source file of this repository: Django's own module prefix"),
    "tests/lock_order_tracker.py": (1, "not about a source file of this repository: Django's own file in a traceback"),
    "tests/makerspaces/test_route_admission_census_cx9_wp4r3b.py": (1, "app prefixes, which the move does not rename"),
    "tests/makerspaces/test_upload_error_contracts_cx7_r1.py": (1, "compares a module name with listed modules; a stale name makes the test itself fail"),
    "tests/parity_0120/bg_eraser/test_names_and_zip.py": (1, "not about a source file of this repository: a photo file name"),
    "tests/parity_0120/i18n_sweep/test_backend_messages_translatable.py": (1, "picks view files by flat name; the move rewrites it"),
    "tests/payments/fundraising_structure_cx14.py": (1, "picks model files by flat name; the move rewrites it"),
    "tests/test_lock_order_guard.py": (1, "one listed file; a stale path makes the guard report it again"),
    "tests/test_write_admission_route_exercise.py": (1, "test file names, which the move does not rename"),
    "tests/write_admission_tracker.py": (1, "not about a source file of this repository: DRF's own module"),
}


def test_every_decision_by_file_name_is_entered_with_a_reason():
    found = _found()
    known = {flat_path(name).as_posix(): count for name, (count, reason) in KNOWN.items()}
    assert all(len(reason) > 20 for _, reason in KNOWN.values())
    different = {name: (known.get(name, 0), found.get(name, 0))
                 for name in sorted(set(known) | set(found)) if known.get(name, 0) != found.get(name, 0)}
    assert different == {}, "file: (entered, found). Enter each new condition in KNOWN with a reason: " + str(different)

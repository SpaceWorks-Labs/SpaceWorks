"""The retained ordering proof inspects execution under the boundary lock."""
import ast

import pytest

from tests.events.preparation_inventory_r16 import EVENTS, source, call_line, dotted
from tests.events.test_key_preparation_structure_r16_cx11a import assert_credential_admission

pytestmark = pytest.mark.area_events


@pytest.mark.parametrize("replacement", [
    "pass",
    "event_authority.require(actor, event, permission)",
])
def test_locked_recheck_removal_or_move_is_rejected(replacement):
    text = (EVENTS / "credentials/boundary.py").read_text(encoding="utf-8-sig")
    needle = "        if revalidate is not None:\n            revalidate(event)"
    changed = text.replace(needle, "        " + replacement, 1)
    assert changed != text
    node = next(child for child in ast.walk(ast.parse(changed))
                if isinstance(child, ast.FunctionDef) and child.name == "event_command")
    with pytest.raises((AssertionError, ValueError)):
        assert_credential_admission(node)


def test_callback_recheck_moved_outside_locked_body_is_rejected():
    text = (EVENTS / "credentials/boundary.py").read_text(encoding="utf-8-sig")
    changed = text.replace("            revalidate(event)", "            pass", 1).replace(
        "    with write_boundary", "    revalidate(target)\n    with write_boundary", 1)
    assert changed != text
    node = next(child for child in ast.walk(ast.parse(changed))
                if isinstance(child, ast.FunctionDef) and child.name == "event_command")
    with pytest.raises((AssertionError, ValueError)):
        assert_credential_admission(node)


@pytest.mark.parametrize("move", [False, True], ids=["removed", "moved-before-module"])
def test_final_locked_permission_check_cannot_be_removed_or_moved_before_admission(move):
    text = (EVENTS / "credentials/boundary.py").read_text(encoding="utf-8-sig")
    permission = "            event_authority.require(actor, event, permission)"
    changed = text.replace(permission, "            pass", 1)
    if move:
        changed = changed.replace('        event.makerspace = require_module_locked',
            '        event_authority.require(actor, event, permission)\n        event.makerspace = require_module_locked', 1)
    assert changed != text
    node = next(child for child in ast.walk(ast.parse(changed))
                if isinstance(child, ast.FunctionDef) and child.name == "event_command")
    with pytest.raises((AssertionError, ValueError)):
        assert_credential_admission(node)


def test_implicit_recipient_decryption_is_censused_and_preceded_by_complete_admission():
    from tests.events.preparation_inventory_r16 import ROOTS
    assert "apps.events.certificates.print_boundary.prepare_scope" in ROOTS
    scope = source("certificates/print_boundary.py", "prepare_scope")
    call = next(child for child in ast.walk(scope) if isinstance(child, ast.Call)
                and dotted(child.func) == "registrations")
    assert {item.arg: ast.unparse(item.value) for item in call.keywords}["prepare_names"] == "True"
    node = source("certificates/print_boundary.py", "print_command")
    assert call_line(node, "admit_capabilities") < call_line(node, "prepare_scope")
    predicate = source("certificates/print_boundary.py", "source_admission")
    assert {"fresh_actor", "event_authority.require", "require_module", "get_object_or_404", "require_eligible", "current"} <= {
        dotted(child.func) for child in ast.walk(predicate) if isinstance(child, ast.Call)}
    assert call_line(predicate, "require") < call_line(predicate, "require_module")


def test_print_preparation_without_its_early_admission_fails_the_closure():
    from tests.events.test_authority_structure_r35_cx11a import authority_admission_failures
    from tests.events.test_key_preparation_structure_r16_cx11a import _declared_capabilities
    relative = "certificates/print_boundary.py"
    text = (EVENTS / relative).read_text(encoding="utf-8-sig")
    changed = text.replace('    admit_capabilities(target, "certificates.print_boundary.print_command", actor=actor, revalidate=admission)',
                           '    pass', 1)
    assert changed != text
    failures = authority_admission_failures(_declared_capabilities(), {relative: changed})
    assert (relative, "print_command", "missing admission before implicit recipient preparation") in failures

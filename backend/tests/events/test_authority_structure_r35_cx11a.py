"""The preparation census closes authority omissions as well as switch omissions."""
import ast

import pytest

from tests.events.preparation_inventory_r16 import EVENTS, boundary_declarations, dotted, source, call_line
from tests.events.test_key_preparation_structure_r16_cx11a import _declared_capabilities

pytestmark = pytest.mark.area_events


SOURCE_CALLBACKS = {
    ("clone_preparation.py", "prepare"): "revalidate",
    ("website_preparation.py", "wrapped"): "revalidate",
    ("certificates/preparation.py", "prepare_issuance"): "admission",
    ("services_staff_grants.py", "create_invite"): "revalidate",
    ("certificates/print_boundary.py", "print_command"): "admission",
}
COMPLETE_CALLBACKS = (
    ("clone_preparation.py", "prepare", "revalidate", {"fresh_actor", "event_authority.require", "event_authority.require_tenant"}),
    ("website_preparation.py", "wrapped", "revalidate", {"_fresh_actor", "event_authority.require", "require_content_authority"}),
    ("certificates/preparation.py", "prepare_issuance", "admission", {"fresh_actor", "event_authority.require", "revalidate", "subject_model"}),
    ("credentials/boundary.py", "event_command", "revalidate", {"fresh_actor", "event_authority.require", "source_revalidate"}),
    ("services_staff_grants.py", "create_invite", "revalidate", {"fresh_actor", "limits.resolve", "limits.limit_in_play", "_preflight"}),
    ("certificates/print_boundary.py", "print_command", "admission", {"source_admission"}),
    ("certificates/print_boundary.py", "print_command", "revalidate", {"admission", "scope.revalidate"}),
)


def authority_admission_failures(declared, extra_sources=None):
    failures = []
    for key, dependencies in declared.items():
        if len([entry for entry in dependencies if entry.startswith("@authority:")]) != 1:
            failures.append(("services_capabilities.py", key, "missing authority declaration"))
    for relative, function, boundary, value, line in boundary_declarations(extra_sources):
        if boundary == "decorator":
            from tests.events.authority_policies_r36_cx11a import decorated_source_failures
            if value.value not in declared:
                failures.append((relative, function, line, "unregistered command"))
            failures.extend(decorated_source_failures(relative, function, extra_sources))
            continue
        text = (extra_sources or {}).get(relative, (EVENTS / relative).read_text(encoding="utf-8-sig")
            if (EVENTS / relative).exists() else "")
        call = next(node for node in ast.walk(ast.parse(text)) if isinstance(node, ast.Call)
            and node.lineno == line and dotted(node.func).split(".")[-1] == boundary.split(".")[-1])
        keywords = {item.arg: item.value for item in call.keywords}
        if (relative, function) == ("certificates/print_boundary.py", "print_command") and boundary.endswith("event_command"):
            expected = "revalidate" if "actor" in keywords else "admission"
            if ast.unparse(keywords.get("revalidate", ast.Constant(None))) != expected:
                failures.append((relative, function, line, "incomplete print source callback"))
        if isinstance(value, ast.Constant):
            if value.value not in declared:
                failures.append((relative, function, line, "unregistered command"))
                continue
            dependencies = declared[value.value]
            if "@authority:system" in dependencies:
                assert "actor" not in keywords, (relative, line, "interactive system command")
                continue
            if "@authority:scope_fence" in dependencies:
                assert value.value == "direct"
                continue
        # event_command adds current actor/permission to the supplied source
        # predicate. Its staff callers can rely on that composite admission.
        if boundary.endswith("event_command") and "actor" in keywords:
            continue
        if boundary.split(".")[-1] not in {"write_boundary", "admit_capabilities", "event_command"}:
            continue  # These adapters construct their complete callback at write_boundary.
        callback = keywords.get("revalidate")
        if callback is None or isinstance(callback, ast.Constant) and callback.value is None:
            failures.append((relative, function, line, "missing complete authority admission"))
        elif (relative, function) in SOURCE_CALLBACKS and ast.unparse(callback) != SOURCE_CALLBACKS[relative, function]:
            failures.append((relative, function, line, "incomplete source callback"))
    for relative, parent, name, required in COMPLETE_CALLBACKS:
        text = (extra_sources or {}).get(relative, (EVENTS / relative).read_text(encoding="utf-8-sig"))
        tree = ast.parse(text)
        outer = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == parent)
        predicate = next(node for node in ast.walk(outer) if isinstance(node, ast.FunctionDef) and node.name == name)
        calls = {dotted(call.func) for call in ast.walk(predicate) if isinstance(call, ast.Call)}
        if not required <= calls:
            failures.append((relative, parent, name, "incomplete authority predicate"))
    from tests.events.authority_policies_r36_cx11a import implicit_print_admission_failures
    failures.extend(implicit_print_admission_failures(extra_sources))
    # Independent recipient projection must carry the originating staff/owner
    # predicate even when the source command also has a later locked admission.
    for path in EVENTS.rglob("*.py"):
        if "migrations" in path.parts:
            continue
        relative = path.relative_to(EVENTS).as_posix()
        text = (extra_sources or {}).get(relative, path.read_text(encoding="utf-8-sig"))
        for call in ast.walk(ast.parse(text)):
            if isinstance(call, ast.Call) and dotted(call.func) == "prepare_issuance":
                if not {"actor", "revalidate"} & {item.arg for item in call.keywords}:
                    failures.append((relative, call.lineno, "missing issuance source admission"))
    return failures


def test_every_preparing_command_declares_and_carries_complete_authority():
    assert authority_admission_failures(_declared_capabilities()) == []


def test_guard_rejects_removed_authority_callback_at_real_preparation_boundary():
    relative = "clone_preparation.py"
    text = (EVENTS / relative).read_text(encoding="utf-8-sig")
    changed = text.replace(', actor=actor, revalidate=revalidate)', ', actor=actor)', 1)
    assert changed != text
    failures = authority_admission_failures(_declared_capabilities(), {relative: changed})
    assert len(failures) == 1
    assert failures[0][0:2] == (relative, "prepare")
    assert failures[0][-1] == "missing complete authority admission"


@pytest.mark.parametrize("original,replacement,reason", [
    ("revalidate=revalidate", "revalidate=lambda fresh: None", "incomplete source callback"),
    ("event_authority.require(live, fresh, EDIT_DETAILS)", "pass", "incomplete authority predicate"),
])
def test_guard_rejects_present_but_incomplete_authority_callback(original, replacement, reason):
    relative = "clone_preparation.py"
    text = (EVENTS / relative).read_text(encoding="utf-8-sig")
    changed = text.replace(original, replacement, 1)
    assert changed != text
    failures = authority_admission_failures(_declared_capabilities(), {relative: changed})
    assert len(failures) == 1 and failures[0][-1] == reason


@pytest.mark.parametrize("command,dependencies", [
    (key, value) for key, value in _declared_capabilities().items()
    if not {"@authority:system", "@authority:scope_fence", "@authority:paid_ledger"} & set(value)
])
def test_every_caller_command_refuses_missing_authority_before_even_reading_target(command, dependencies):
    from apps.events.services_capability_rules import admit_declared
    with pytest.raises(RuntimeError, match="Command authority requires complete live revalidation"):
        admit_declared(None, dependencies, revalidate=None, paid_order_id=None, actor=None, context={})


def test_guard_rejects_unregistered_command_and_missing_authority_requirement():
    declared = _declared_capabilities()
    declared.pop("clone_preparation.prepare")
    failures = authority_admission_failures(declared)
    assert any(row[-1] == "unregistered command" for row in failures)
    declared = _declared_capabilities()
    declared["clone_preparation.prepare"] = ("events",)
    assert ("services_capabilities.py", "clone_preparation.prepare", "missing authority declaration") in authority_admission_failures(declared)


@pytest.mark.parametrize("relative,function,checks", [
    ("clone_preparation.py", "revalidate", {"fresh_actor", "event_authority.require", "event_authority.require_tenant"}),
    ("website_preparation.py", "revalidate", {"_fresh_actor", "event_authority.require", "require_content_authority"}),
    ("certificates/preparation.py", "admission", {"fresh_actor", "event_authority.require", "revalidate"}),
    ("credentials/boundary.py", "revalidate", {"fresh_actor", "event_authority.require", "source_revalidate"}),
    ("services_staff_grants.py", "_redeem_admission", {"fresh_actor", "get_object_or_404", "limit_in_play", "_preflight"}),
])
def test_complete_callbacks_retain_current_actor_and_object_policy(relative, function, checks):
    node = (next(child for child in ast.walk(source(relative, "prepare"))
        if isinstance(child, ast.FunctionDef) and child.name == function)
        if relative == "clone_preparation.py" else source(relative, function))
    assert checks <= {dotted(call.func) for call in ast.walk(node) if isinstance(call, ast.Call)}


def test_shared_authority_callback_precedes_capabilities_and_private_preparation():
    node = source("services_capability_rules.py", "admit_declared")
    assert call_line(node, "fresh_actor") < call_line(node, "revalidate") < call_line(node, "require_module")
    node = source("certificates/preparation.py", "prepare_issuance")
    assert call_line(node, "admit_capabilities") < call_line(node, "selected_template") < call_line(node, "get_or_create_active_dek")

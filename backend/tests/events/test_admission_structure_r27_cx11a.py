"""Source mutations must expose missing admissions and owning dependencies."""
import ast
import pytest

from tests.events.preparation_inventory_r16 import EVENTS, boundary_declarations, dotted, preparation_admission_failures, source
from tests.events.test_key_preparation_structure_r16_cx11a import _declared_capabilities

pytestmark = pytest.mark.area_events

PROGRAMME = "@programme:events.hackathons|events.applications"
SUBJECT = "@role_subject:volunteer=events.volunteering|mentor=events.mentoring"
CHILD = "event_reimbursements?inline_reimbursement"
REQUIRED = {
    "programme.prepared_forms.prepare": ("@preflight", "@application_subject:events.hackathons|events.applications", SUBJECT, CHILD),
    "programme.forms.save_form": ("@revalidate", "@application_form:events.hackathons|events.applications",
        "events.volunteering?volunteer_form", "events.mentoring?mentor_form", "events.mentor_rounds?round_form",
        "events.mentoring?round_form", "events.hackathons?round_form", "events.hackathons?track_form"),
    "hackathons.admission_workflow.save_application": ("@revalidate", PROGRAMME, CHILD),
    "inline_forms.prepare": ("@preflight", CHILD),
    "staged_forms.response_workflow.prepare": ("@preflight", CHILD),
    "judging.views_sponsors.post": ("@revalidate", PROGRAMME),
    **{"submissions.gallery_consent_workflow." + name: ("@revalidate", PROGRAMME) for name in ("grant", "withdraw")},
    **{"submissions.gallery_workflow." + name: ("@revalidate", PROGRAMME, "judge:events.project_gallery")
       for name in ("publish", "hide", "amend", "correct_result")},
}
REQUIRED = {key: ("events", *values) for key, values in REQUIRED.items()}


def dependency_failures(declared):
    return [(path, function, boundary, value.value, "missing owning dependency", dependency)
        for path, function, boundary, value, _ in boundary_declarations()
        if isinstance(value, ast.Constant) and value.value in REQUIRED
        for dependency in REQUIRED[value.value] if dependency not in declared[value.value]]


def locked_failures(text):
    tree = ast.parse(text)
    node = next(child for child in tree.body if isinstance(child, ast.FunctionDef) and child.name == "write_boundary")
    calls = [child for child in ast.walk(node) if isinstance(child, ast.Call)]
    admissions = sorted(child.lineno for child in calls if dotted(child.func) == "admit_capabilities")
    lock = max(child.lineno for child in calls if dotted(child.func) == "lock_authority")
    yield_line = max(child.lineno for child in ast.walk(node) if isinstance(child, ast.Yield))
    if not (len(admissions) == 2 and lock < admissions[1] < yield_line):
        return [("services_write_boundary.py", "write_boundary", "missing locked admission")]
    refreshes = [child for child in ast.walk(node) if isinstance(child, ast.Assign)
        and isinstance(child.value, ast.Call) and dotted(child.value.func) == "lock_authority"
        and [ast.unparse(target) for target in child.targets] == ["actor"]]
    checks = [child for child in calls if dotted(child.func) == "event_authority._active"
        and [ast.unparse(arg) for arg in child.args] == ["actor"] and lock < child.lineno < admissions[1]]
    repeats = [child for child in calls if dotted(child.func) == "admit_capabilities" and child.lineno == admissions[1]]
    actor = next(item.value for item in repeats[0].keywords if item.arg == "actor")
    contexts = [child for child in ast.walk(node) if isinstance(child, ast.Assign)
        and [ast.unparse(target) for target in child.targets] == ["capability_context['actor']"]
        and ast.unparse(child.value) == "actor" and lock < child.lineno < admissions[1]]
    return [] if refreshes and checks and contexts and ast.unparse(actor) == "actor" else [
        ("services_write_boundary.py", "write_boundary", "missing fresh locked actor admission")]


def test_every_preparation_site_and_locked_repeat_retains_its_declared_dependencies():
    declared = _declared_capabilities()
    assert preparation_admission_failures(declared) == []
    assert dependency_failures(declared) == []
    assert locked_failures((EVENTS / "services_write_boundary.py").read_text(encoding="utf-8-sig")) == []


def test_removing_early_admission_fails_while_later_boundary_keeps_the_same_key():
    path = "submissions/integrity_jobs.py"
    text = (EVENTS / path).read_text(encoding="utf-8-sig")
    tree = ast.parse(text)
    call = next(node for node in ast.walk(tree) if isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Call) and dotted(node.value.func) == "admit_capabilities")
    lines = text.splitlines(keepends=True)
    lines[call.lineno - 1:call.end_lineno] = ["\n"] * (call.end_lineno - call.lineno + 1)
    mutated = "".join(lines)
    key = "submissions.integrity_jobs.run_check"
    preparation = next(child for child in ast.walk(tree) if isinstance(child, ast.Call)
                       and dotted(child.func) == "prepare_documents")
    assert any(site[2].endswith("write_boundary") and isinstance(site[3], ast.Constant) and site[3].value == key
               for site in boundary_declarations({path: mutated}) if site[0] == path)
    assert preparation_admission_failures(_declared_capabilities(), {path: mutated}) == [
        (path, "run_check", "prepare_documents", preparation.lineno, preparation.col_offset,
         "missing preceding admission", key)]


@pytest.mark.parametrize("key,dependency", [(key, dependency) for key, values in REQUIRED.items() for dependency in values])
def test_removing_any_owning_dependency_fails_at_every_affected_entry(key, dependency):
    declared = _declared_capabilities()
    declared[key] = tuple(value for value in declared[key] if value != dependency)
    expected = [(path, function, boundary, key, "missing owning dependency", dependency)
        for path, function, boundary, value, _ in boundary_declarations()
        if isinstance(value, ast.Constant) and value.value == key]
    assert expected
    assert dependency_failures(declared) == expected


def test_removing_locked_admission_is_detected_independently_of_early_admission():
    text = (EVENTS / "services_write_boundary.py").read_text(encoding="utf-8-sig")
    boundary = next(child for child in ast.parse(text).body
        if isinstance(child, ast.FunctionDef) and child.name == "write_boundary")
    calls = sorted((node for node in ast.walk(boundary) if isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Call) and dotted(node.value.func) == "admit_capabilities"), key=lambda node: node.lineno)
    assert len(calls) == 2
    lines, call = text.splitlines(keepends=True), calls[1]
    lines[call.lineno - 1:call.end_lineno] = ["\n"] * (call.end_lineno - call.lineno + 1)
    assert locked_failures("".join(lines)) == [("services_write_boundary.py", "write_boundary", "missing locked admission")]


def test_complete_live_predicate_and_child_context_reach_every_application_entry_and_locked_repeat():
    node = source("hackathons/admission_workflow.py", "save_application")
    calls = [child for child in ast.walk(node) if isinstance(child, ast.Call)]
    entries = {dotted(child.func): {item.arg: ast.unparse(item.value) for item in child.keywords}
        for child in calls if dotted(child.func) in {"admit_capabilities", "owning_admission", "command"}}
    assert set(entries) == {"admit_capabilities", "owning_admission", "command"}
    assert entries["admit_capabilities"]["revalidate"] == "revalidate"
    assert entries["admit_capabilities"]["context"] == "context"
    assert entries["owning_admission"]["revalidate"] == "revalidate"
    assert entries["owning_admission"][None] == "context"  # **context crosses the form adapter.
    assert entries["command"]["gate"] == "revalidate"
    assert entries["command"]["capability_context"] == "context"
    writer = source("hackathons/admission_transactions.py", "command")
    boundary = next(child for child in ast.walk(writer) if isinstance(child, ast.Call) and dotted(child.func) == "write_boundary")
    keywords = {item.arg: ast.unparse(item.value) for item in boundary.keywords}
    assert (keywords["revalidate"], keywords["capability_context"]) == ("revalidate", "capability_context")
    common = source("services_write_boundary.py", "write_boundary")
    admissions = [child for child in ast.walk(common) if isinstance(child, ast.Call) and dotted(child.func) == "admit_capabilities"]
    assert len(admissions) == 2
    for child in admissions:
        assert ast.unparse(child.args[1]) == "command"
        keywords = {item.arg: ast.unparse(item.value) for item in child.keywords}
        assert (keywords["revalidate"], keywords["context"]) == ("revalidate", "capability_context")


def test_nested_form_preflight_and_locked_authorization_use_distinct_resolvers():
    node = source("programme/forms.py", "save_form")
    call = next(child for child in ast.walk(node) if isinstance(child, ast.Call) and dotted(child.func) == "execute_command")
    keywords = {item.arg: item.value for item in call.keywords}
    early, locked = keywords["authorize"].body, keywords["authorize_locked"].body
    assert dotted(early.func) == dotted(locked.func) == "resolve_form"
    assert {item.arg: ast.unparse(item.value) for item in early.keywords} == {
        "actor": "live", "key": "key", "selector": "selector"}
    assert {item.arg: ast.unparse(item.value) for item in locked.keywords} == {
        "actor": "held", "key": "key", "selector": "selector", "locked": "True"}
    command = source("programme/commands.py", "execute_command")
    fenced = next(child for child in ast.walk(command) if isinstance(child, ast.Call) and dotted(child.func) == "_execute_fenced")
    assert {item.arg: ast.unparse(item.value) for item in fenced.keywords}["authorize"] == "authorize_locked or authorize"


def test_discarding_or_not_validating_the_locked_actor_is_detected():
    text = (EVENTS / "services_write_boundary.py").read_text(encoding="utf-8-sig")
    for before, after in (("actor = lock_authority(actor, resource)", "lock_authority(actor, resource)"),
            ("if interactive and not event_authority._active(actor):", "if False:")):
        assert before in text
        assert locked_failures(text.replace(before, after)) == [
            ("services_write_boundary.py", "write_boundary", "missing fresh locked actor admission")]


def owning_calls(path, function):
    node = source(path, function)
    return [(child, item.context_expr) for child in ast.walk(node) if isinstance(child, ast.With)
        for item in child.items if isinstance(item.context_expr, ast.Call)
        and dotted(item.context_expr.func) == "owning_admission"]


def test_complete_source_admission_encloses_base_and_inline_engines():
    sites = [("services_registration_preparation.py", "wrapped", "prepare"),
        ("inline_forms.py", "wrapped", "prepare"),
        ("hackathons/admission_workflow.py", "save_application", "ports().forms.prepare"),
        ("hackathons/admission_workflow.py", "save_application", "inline_forms.prepare")]
    for path, function, engine in sites:
        matches = [(scope, call) for scope, call in owning_calls(path, function)
            if any(isinstance(node, ast.Call) and ast.unparse(node.func) == engine for node in ast.walk(scope))]
        assert len(matches) == 1, (path, engine)
        keywords = {item.arg: ast.unparse(item.value) for item in matches[0][1].keywords}
        assert "revalidate" in keywords and None in keywords, (path, engine)
        assert keywords[None] == ("context" if "admission_workflow" in path else "values")
    for path, function in (("inline_forms.py", "prepare"), ("staged_forms/response_workflow.py", "prepare"),
                           ("programme/prepared_forms.py", "prepare")):
        node = source(path, function)
        calls = [child for child in ast.walk(node) if isinstance(child, ast.Call)]
        admission = next(child for child in calls if dotted(child.func) == "admit_capabilities")
        keywords = {item.arg: ast.unparse(item.value) for item in admission.keywords}
        assert keywords["revalidate"] in {"source_admission", "revalidate"}
        forwarding = next(child for child in calls if dotted(child.func) == "source_admission")
        engine = next(child for child in calls if dotted(child.func) in {"prepare_inline", "validate_submission"})
        assert forwarding.lineno < engine.lineno
    owner = source("programme/prepared_forms.py", "source_admission")
    assert {dotted(child.func) for child in ast.walk(owner) if isinstance(child, ast.Call)} >= {
        "predicate", "require_preparation_gates"}


def test_return_window_uses_edit_details_and_the_refreshed_callback_actor():
    node = source("equipment_window.py", "set_return_hours")
    admissions = [child for child in ast.walk(node) if isinstance(child, ast.Call)
                  and dotted(child.func) == "planning_event"]
    assert len(admissions) == 2
    assert [ast.unparse(child.args[3]) for child in admissions] == ["event_permissions.EDIT_DETAILS"] * 2
    callback = next(child for child in admissions if isinstance(child.args[0], ast.Subscript))
    assert ast.unparse(callback.args[0]) == "context['actor']"
    boundary = next(child for child in ast.walk(node) if isinstance(child, ast.Call)
                    and dotted(child.func) == "write_boundary")
    assert {item.arg: ast.unparse(item.value) for item in boundary.keywords}["capability_context"] == "context"


def test_gallery_early_and_locked_gates_authorize_metadata_before_private_projection():
    identity = source("submissions/gallery_consent_workflow.py", "team_identity")
    calls = [child for child in ast.walk(identity) if isinstance(child, ast.Call)]
    assert not {ast.unparse(child.func).rsplit(".", 1)[-1] for child in calls} & {"snapshot", "snapshots", "stage_snapshots"}
    assert "project" not in {child.attr for child in ast.walk(identity) if isinstance(child, ast.Attribute)}
    scoped = next(child for child in calls if isinstance(child.func, ast.Attribute) and child.func.attr == "filter"
                  and {item.arg for item in child.keywords} >= {"pk", "submission__event_id", "submission__team_id"})
    assert {item.arg: ast.unparse(item.value) for item in scoped.keywords} == {
        "pk": "snapshot_id", "submission__event_id": "event_id", "submission__team_id": "team_id"}
    loader = source("submissions/gallery_consent_workflow.py", "team_snapshot")
    calls = [child for child in ast.walk(loader) if isinstance(child, ast.Call)]
    assert next(child.lineno for child in calls if dotted(child.func) == "team_identity") < next(
        child.lineno for child in calls if isinstance(child.func, ast.Attribute) and child.func.attr == "snapshot")
    for name in ("grant", "withdraw"):
        node = source("submissions/gallery_consent_workflow.py", name)
        boundary = next(child for child in ast.walk(node) if isinstance(child, ast.Call) and dotted(child.func) == "mutation")
        gate = next(item.value for item in boundary.keywords if item.arg == "gate")
        assert dotted(gate.body.func) == "team_identity"
        assert min(child.lineno for child in ast.walk(node) if isinstance(child, ast.Call)
                   and dotted(child.func) == "team_identity") < boundary.lineno

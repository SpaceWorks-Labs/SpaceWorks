"""Pin the owner predicate and its forwarding into both shared admissions."""
import ast

import pytest

from tests.events.preparation_inventory_r16 import EVENTS, dotted, source
from tests.events.test_admission_structure_r27_cx11a import dependency_failures
from tests.events.test_key_preparation_structure_r16_cx11a import _declared_capabilities

pytestmark = pytest.mark.area_events
KEY = "profile_photos.selection_workflow.select"


def owner_admission_failures(text):
    tree = ast.parse(text)
    select = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "select")
    predicate = next(node for node in select.body if isinstance(node, ast.FunctionDef) and node.name == "revalidate")
    calls = [node for node in ast.walk(predicate) if isinstance(node, ast.Call)]
    required = [node for node in calls if dotted(node.func) == "require_owner_event"
                and [ast.unparse(arg) for arg in node.args] == ["event", "User.objects.get(pk=actor.pk)"]]
    boundary = next(node for node in ast.walk(select) if isinstance(node, ast.Call) and dotted(node.func) == "event_command")
    keywords = {item.arg: ast.unparse(item.value) for item in boundary.keywords}
    return [] if required and keywords.get("revalidate") == "revalidate" else ["missing fresh owner admission"]


def test_photo_owner_predicate_is_required_and_forwarded_to_both_shared_admissions():
    declared = _declared_capabilities()
    assert declared[KEY] == ("@authority:complete_source", "events", "@revalidate")
    assert dependency_failures(declared) == []
    text = (EVENTS / "profile_photos/selection_workflow.py").read_text(encoding="utf-8-sig")
    assert owner_admission_failures(text) == []
    for before, after in (("require_owner_event(event, User.objects.get(pk=actor.pk))", "require_owner_event(event, actor)"),
                          ("revalidate=revalidate", "revalidate=None")):
        assert before in text
        assert owner_admission_failures(text.replace(before, after)) == ["missing fresh owner admission"]
    boundary = source("credentials/boundary.py", "event_command")
    forwarding = next(node for node in ast.walk(boundary) if isinstance(node, ast.Call) and dotted(node.func) == "write_boundary")
    assert {item.arg: ast.unparse(item.value) for item in forwarding.keywords}["revalidate"] == "revalidate"
    shared = source("services_write_boundary.py", "write_boundary")
    admissions = [node for node in ast.walk(shared) if isinstance(node, ast.Call) and dotted(node.func) == "admit_capabilities"]
    assert len(admissions) == 2
    for node in admissions:
        assert {item.arg: ast.unparse(item.value) for item in node.keywords}["revalidate"] == "revalidate"
    select = source("profile_photos/selection_workflow.py", "select")
    assert any(isinstance(node, ast.Call) and dotted(node.func) == "require_owner_event"
               and [ast.unparse(arg) for arg in node.args] == ["event", "actor"] for node in ast.walk(select))


def source_admission_failures(text):
    select = next(node for node in ast.parse(text).body if isinstance(node, ast.FunctionDef) and node.name == "select")
    predicate = next(node for node in select.body if isinstance(node, ast.FunctionDef) and node.name == "revalidate")
    requested = next((node for node in predicate.body if isinstance(node, ast.If)
                      and ast.unparse(node.test) == "profile_id is not None"), None)
    if requested is None:
        return ["missing fresh source admission"]
    calls = [node for node in ast.walk(requested) if isinstance(node, ast.Call)]
    # The freshly selected row is read as MemberProfile.objects.select_related(...).filter(...): a filter on a call
    # result has no dotted name, so match the method by attribute rather than by a dotted path.
    matching = [node for node in calls if isinstance(node.func, ast.Attribute) and node.func.attr == "filter" and
                {item.arg: ast.unparse(item.value) for item in node.keywords} == {
                    "pk": "profile_id", "membership_id": "membership_id", "membership__user_id": "actor.pk"}]
    fresh = any(dotted(node.func) == "MemberProfile.objects.select_related" and
                {ast.literal_eval(arg) for arg in node.args} == {"membership__user", "membership__makerspace"}
                for node in calls)
    live = any(isinstance(node, ast.If) and ast.unparse(node.test) ==
               "not requested or not source_live(requested, actor.pk)" and
               any(isinstance(child, ast.Raise) and ast.unparse(child.exc) == "NotFound()"
                   for child in node.body) for node in ast.walk(requested))
    return [] if matching and fresh and live else ["missing fresh source admission"]


def test_requested_source_is_fresh_and_live_before_preparation_creation_and_receipt_replay():
    text = (EVENTS / "profile_photos/selection_workflow.py").read_text(encoding="utf-8-sig")
    assert source_admission_failures(text) == []
    mutations = (("source_live(requested, actor.pk)", "True"),
                 ("membership__user_id=actor.pk", "membership__user_id=0"),
                 ("membership_id=membership_id", "membership_id=0"),
                 ('"membership__makerspace",', '"membership",'),
                 ("if profile_id is not None:", "if False:"))
    for before, after in mutations:
        assert before in text
        assert source_admission_failures(text.replace(before, after)) == ["missing fresh source admission"]
    select = source("profile_photos/selection_workflow.py", "select")
    boundary = next(node for node in ast.walk(select) if isinstance(node, ast.Call) and dotted(node.func) == "event_command")
    keywords = {item.arg: ast.unparse(item.value) for item in boundary.keywords}
    assert keywords["revalidate"] == "revalidate" and keywords["tenant_ids"] == "tenant_ids"
    locked = next(node for node in select.body if isinstance(node, ast.With))
    checks = [node.lineno for node in ast.walk(locked) if isinstance(node, ast.Call) and dotted(node.func) == "revalidate"]
    creation = next(node for node in ast.walk(locked) if isinstance(node, ast.Call)
                    and dotted(node.func) == "EventMemberPresentation.objects.get_or_create")
    receipt = next(node for node in ast.walk(locked) if isinstance(node, ast.Call)
                   and dotted(node.func) == "EventPresentationCommand.objects.filter")
    assert len(checks) == 1 and checks[0] < creation.lineno < receipt.lineno
    assert any(isinstance(node, ast.Call) and dotted(node.func) == "source_live"
               and [ast.unparse(arg) for arg in node.args] == ["profile", "actor.pk"] for node in ast.walk(locked))
    assert "previous.selected_profile_id if previous else None" in text

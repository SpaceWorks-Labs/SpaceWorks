"""R20 closes the real predicates; a non-null but incomplete gate cannot pass."""
import ast
from copy import deepcopy

import pytest

from tests.events.preparation_inventory_r16 import EVENTS, source
from tests.events.test_prize_owner_structure_r32_cx11a import calls

pytestmark = pytest.mark.area_events


def nested(node, name):
    return next(n for n in node.body if isinstance(n, ast.FunctionDef) and n.name == name)


def claim_failures(finance, member):
    failures = []
    gate = nested(finance, "gate")
    if not calls(gate, "active_member") or not calls(nested(member, "gate"), "active_member"):
        failures.append("fresh active person")
    filters = calls(gate, "HackathonPrizeClaim.objects.filter")
    expected = {"event": "event", "share_id": "share_id", "share__event": "event",
                "submitted_at__isnull": "False", "cleared_at__isnull": "True"}
    if not filters or {k.arg: ast.unparse(k.value) for k in filters[0].keywords} != expected:
        failures.append("live scoped claim metadata")
    if calls(gate, "runtime().snapshot"):
        failures.append("private projection")
    return failures


def test_claim_predicates_refresh_account_and_resolve_addressed_live_metadata():
    finance = source("judging/prize_claims.py", "_finance_mutation")
    member = source("judging/prize_claims.py", "_member_mutation")
    assert claim_failures(finance, member) == []
    for original in (finance, member):
        mutant = deepcopy(original)
        gate = nested(mutant, "gate")
        gate.body = [n for n in gate.body if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)
            and ast.unparse(n.value.func) == "active_member")]
        assert claim_failures(mutant if original is finance else finance,
                              mutant if original is member else member) == ["fresh active person"]
    for keyword in ("event", "share_id", "share__event", "submitted_at__isnull", "cleared_at__isnull"):
        mutant = deepcopy(finance)
        query = calls(nested(mutant, "gate"), "HackathonPrizeClaim.objects.filter")[0]
        query.keywords = [k for k in query.keywords if k.arg != keyword]
        assert claim_failures(mutant, member) == ["live scoped claim metadata"]
    for name in ("verify", "reveal"):
        entry = source("judging/prize_claims.py", name)
        assert [ast.unparse(arg) for arg in calls(entry, "_finance_mutation")[0].args] == ["event_id", "share_id", "actor"]
    for node in (finance, member):
        admission = calls(node, "admit_capabilities")[0]
        assert {k.arg: ast.unparse(k.value) for k in admission.keywords}["revalidate"] == "gate"
        assert calls(node, "gate")[0].lineno < admission.lineno < calls(node, "claim_key")[0].lineno
        assert {k.arg: ast.unparse(k.value) for k in calls(node, "mutation")[0].keywords}["gate"] == "gate"
    gate = nested(finance, "gate")
    assert calls(gate, "HackathonPrizeClaim.objects.filter")[0].lineno < calls(gate, "runtime().require_programme")[0].lineno


def admission_failures(node):
    text = ast.unparse(node)
    required = ("require_member_account(actor)", "require_active_principal(actor, event.makerspace)",
        "claim_context(actor) is None", "'full_session_required'", "'canonical_participation_required'",
        "EventRegistration.objects.filter(event=event, member=actor)",
        "HackathonApplication.objects.filter(event=event, member=actor)",
        "MakerspaceMembership.objects.filter(user=actor, makerspace=event.makerspace)",
        ".exclude(status='active')", "'account_restricted'", "require_virtual_context(event, actor)",
        "status__in=('registered', 'attended', 'pending_approval', 'waitlisted')")
    return [part for part in required if part not in text]


def test_stage_callback_repeats_complete_current_admission_before_preparation_and_receipts():
    policy = source("staged_forms/transactions.py", "owner_admission")
    assert admission_failures(policy) == []
    for name in ("require_member_account", "require_active_principal", "require_virtual_context",
                 "claim_context", "MakerspaceMembership.objects.filter",
                 "EventRegistration.objects.filter", "HackathonApplication.objects.filter"):
        mutant = deepcopy(policy)
        target = calls(mutant, name)[0]
        target.func = ast.Name(id="incomplete_admission", ctx=ast.Load())
        assert admission_failures(mutant)
    command = source("staged_forms/transactions.py", "command")
    predicate = nested(command, "revalidate")
    assert [ast.unparse(arg) for arg in calls(predicate, "fresh_actor")[0].args] == ["actor"]
    assert [ast.unparse(arg) for arg in calls(predicate, "admit_owner")[0].args] == ["fresh", "live"]
    owner = nested(command, "admit_owner")
    standing = calls(owner, "require_event_standing")[0]
    subject = calls(owner, "owner_subject")[0]
    admission = calls(owner, "owner_admission")[0]
    assert [ast.unparse(arg) for arg in subject.args] == ["event", "actor", "action"]
    assert [ast.unparse(arg) for arg in admission.args] == ["event", "actor"]
    assert {k.arg: ast.unparse(k.value) for k in admission.keywords} == {
        "virtual": "virtual", "draft_stage_id": "draft_stage_id", "operation_id": "data['operation_id']",
    }
    assert standing.lineno < subject.lineno < admission.lineno
    checks = calls(command, "admit_owner")
    assert len(checks) == 3
    early, locked = [check for check in checks if check.lineno != calls(predicate, "admit_owner")[0].lineno]
    assert early.lineno < calls(command, "admit_capabilities")[0].lineno < calls(command, "prepared_keys")[0].lineno
    assert calls(command, "lock_authority")[0].lineno < locked.lineno < calls(command, "EventCommandReceipt.objects.filter")[0].lineno
    hint = source("staged_forms/transactions.py", "replay_before_prepare")
    assert calls(hint, "fresh_actor")[0].lineno < calls(hint, "owner_admission")[0].lineno < calls(hint, "EventCommandReceipt.objects.filter")[0].lineno


def test_http_owner_predicate_precedes_optional_module_disclosure_at_actual_handlers():
    boundary = source("staged_forms/http.py", "member_event")
    # Since 9d59bd46f (decision 1235) the event lookup is a filtered .first() that raises the bare 404 itself, and the
    # standing check answers that same 404 before the owner predicate, which still precedes module disclosure.
    lookup = calls(boundary, "Event.objects.select_related('makerspace').filter")
    assert lookup[0].lineno < calls(boundary, "require_event_standing")[0].lineno < calls(boundary, "owner_subject")[0].lineno < calls(boundary, "require_module")[0].lineno
    handlers = {
        "views_member.py": {"StageDraftView.post", "StageResponseView.get", "save_response"},
        "views_uploads.py": {"StageFileCreateView.post", "StageFileDetailView.get", "StageFileDetailView.delete", "StageFileCompleteView.post"},
    }
    for filename, names in handlers.items():
        tree = ast.parse((EVENTS / "staged_forms" / filename).read_text(encoding="utf-8-sig"))
        nodes = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
        for cls in (node for node in tree.body if isinstance(node, ast.ClassDef)):
            nodes.update({cls.name + "." + node.name: node for node in cls.body if isinstance(node, ast.FunctionDef)})
        for name in names:
            invocation = calls(nodes[name], "member_event")[0]
            assert "action" in {k.arg for k in invocation.keywords}, name

    authorize = source("staged_forms/upload_reads.py", "authorize")
    assert calls(authorize, "member_event")[0].lineno < calls(authorize, "require_module")[0].lineno
    assert {k.arg for k in calls(authorize, "member_event")[0].keywords} == {"action", "stage_form_id"}
    subject = ast.unparse(source("staged_forms/transactions.py", "owner_subject"))
    for predicate in (
        "StageFormResponse.objects.filter(event=event, pk=target, owner_member=actor)",
        "StageFormAssignment.objects.filter(event=event, stage_form_id=target, owner_member=actor)",
        "StageFormAsset.objects.filter(event=event, pk=target, owner_member=actor)",
        "assets.filter(assignment__stage_form_id=stage_form_id)",
        "EventStageForm.objects.filter(event=event, pk=target, state='published')",
    ):
        assert predicate in subject

"""Pin actual owner predicates, their forwarding, and locked-before-receipt order."""
import ast

import pytest

from tests.events.preparation_inventory_r16 import EVENTS, dotted, source

pytestmark = pytest.mark.area_events

OWNER_GATES = {
    ("prize_shares", "propose"): "lambda event: winning_owner(event, award_id, actor)",
    ("prize_shares", "respond"): "lambda event: share_owner(event, share_id, actor)",
    ("prize_shares", "record_split"): "lambda event: recorder_owner(event, actor, award_id=award_id)",
    ("payouts", "record_payout"): 'lambda event: recorder_owner(event, actor, award_id=values["award_id"])',
    ("payouts", "reverse_payout"): "lambda event: recorder_owner(event, actor, payout_id=payout_id)",
    ("prize_outcomes", "fulfil"): "lambda event: recorder_owner(event, actor, award_id=award_id)",
    ("prize_outcomes", "resolve_recovery"): "lambda event: recorder_owner(event, actor, outcome_id=outcome_id)",
    ("prize_repayment_void", "void_repayment"): 'lambda event: recorder_owner(event, actor, outcome_id=repaid["resolves_id"])',
    ("prize_outcomes", "forfeit"): "gate",
    ("peoples_choice_payouts", "record_payout"): 'lambda event: recorder_owner(event, actor, standing_id=values["standing_id"])',
    ("deposits", "settle"): "lambda event: recorder_owner(event, actor, deposit=True)",
}


def owner_gate_failures(module, function, text=None):
    node = source("judging/" + module + ".py", function) if text is None else next(
        n for n in ast.parse(text).body if isinstance(n, ast.FunctionDef) and n.name == function)
    boundary = next(n for n in ast.walk(node) if isinstance(n, ast.Call) and dotted(n.func) == "mutation")
    gate = next((ast.unparse(k.value) for k in boundary.keywords if k.arg == "gate"), None)
    expected = ast.unparse(ast.parse(OWNER_GATES[module, function], mode="eval").body)
    return [] if gate == expected else ["missing actual owner predicate"]


@pytest.mark.parametrize("module,function", OWNER_GATES)
def test_each_prize_finance_and_member_command_forwards_its_actual_owner_predicate(module, function):
    text = (EVENTS / "judging" / (module + ".py")).read_text(encoding="utf-8-sig")
    assert owner_gate_failures(module, function, text) == []
    before = "gate=" + OWNER_GATES[module, function]
    assert before in text
    assert owner_gate_failures(module, function, text.replace(before, "gate=lambda event: None")) == [
        "missing actual owner predicate"]


def calls(node, name):
    return sorted((n for n in ast.walk(node) if isinstance(n, ast.Call) and ast.unparse(n.func) == name),
                  key=lambda n: n.lineno)


def test_winner_and_share_predicates_use_scoped_metadata_before_private_projection():
    owner = source("judging/prize_shares.py", "winning_owner")
    text = ast.unparse(owner)
    assert not calls(owner, "runtime().snapshot")
    assert "result__event=event" in text and "pk=award_id" in text and "result_id=result_id" in text
    assert "submission__event=event" in text
    assert 'values(\'sealed_member_ids\', \'submission__team_id\')' in text
    assert "snapshot is None or actor.pk not in snapshot['sealed_member_ids']" in text
    assert "leader_of(subject) != actor.pk" in text
    assert "status=403" in text and "'leader_required'" in text
    share = source("judging/prize_shares.py", "share_owner")
    filters = next(n for n in ast.walk(share) if isinstance(n, ast.Call) and dotted(n.func).endswith(".filter"))
    assert {k.arg: ast.unparse(k.value) for k in filters.keywords} == {
        "event": "event", "pk": "share_id", "member": "actor"}
    recorder = ast.unparse(source("judging/payouts.py", "require_recorder"))
    # The money authority is read from the FRESH actor; without it the refusal is `deny_local` (staff standing 403, no
    # standing 404, 593(1)) and the capability gate answers first inside it (`before=`), never after a disclosure.
    assert "live = fresh_actor(actor)" in recorder and "may_record(live, event.makerspace_id)" in recorder
    assert recorder.index("may_record(") < recorder.index("deny_local(") < recorder.index("before=lambda")
    assert "raise" not in recorder  # the only refusal is deny_local; a bare 404 would hide standing from staff
    assert recorder.index("deny_local(") < recorder.rindex("require_capability(event, PRIZE_PAYOUTS)")
    union = ast.unparse(source("judging/payouts.py", "may_record"))
    assert "rbac.Action.RECORD_PAYMENT" in union and " or rbac.can(actor, rbac.Action.MANAGE_EVENTS" in union


def test_finance_owner_helper_checks_current_authority_and_every_addressed_row():
    node = source("judging/prize_access.py", "recorder_owner")
    assert len(calls(node, "require_recorder")) == len(calls(node, "require_settler")) == 1
    assert [ast.unparse(arg) for arg in calls(node, "_published_award")[0].args] == ["event", "award_id"]
    filters = [child for child in ast.walk(node) if isinstance(child, ast.Call)
               and ast.unparse(child.func).endswith(".objects.filter")]
    assert len(filters) == 4
    for child in filters:
        keys = {k.arg: ast.unparse(k.value) for k in child.keywords}
        assert keys.get("event", keys.get("result__event")) == "event"
    # The share is looked up across the award's lineage (a re-published award keeps its shares), still in the event.
    share = [child for child in calls(node, "lineage_shares(award).filter")]
    assert [[(k.arg, ast.unparse(k.value)) for k in child.keywords] for child in share] == [
        [("event", "event"), ("pk", "share_id")]]
    assert "award_id__in=lineage_ids(award)" in ast.unparse(source("judging/payout_split.py", "lineage_shares"))
    assert calls(node, "require_recorder")[0].lineno < calls(node, "_published_award")[0].lineno


def test_owner_gate_runs_before_preparation_and_under_canonical_locks_before_receipts():
    boundary = source("judging/boundary.py", "mutation")
    predicate = next(n for n in boundary.body if isinstance(n, ast.FunctionDef) and n.name == "revalidate")
    assert calls(predicate, "gate")[0].lineno < calls(predicate, "runtime().require_programme")[0].lineno
    locked = next(n for n in boundary.body if isinstance(n, ast.With))
    assert calls(locked, "runtime().lock_authority")[0].lineno < calls(locked, "gate")[0].lineno < next(
        n.lineno for n in ast.walk(locked) if isinstance(n, ast.Yield))
    early = [n for n in boundary.body if isinstance(n, ast.If) and ast.unparse(n.test) == "gate is not None"]
    assert len(early) == 1 and early[0].lineno < calls(boundary, "write_boundary")[0].lineno
    writer = calls(boundary, "write_boundary")[0]
    assert {k.arg: ast.unparse(k.value) for k in writer.keywords}["revalidate"] == "revalidate"
    shared = source("services_write_boundary.py", "write_boundary")
    admissions = calls(shared, "admit_capabilities")
    assert len(admissions) == 2
    assert all({k.arg: ast.unparse(k.value) for k in n.keywords}["revalidate"] == "revalidate" for n in admissions)
    assert admissions[0].lineno < calls(shared, "prepare_tenants")[0].lineno
    assert calls(shared, "lock_authority")[0].lineno < admissions[1].lineno
    for module, function in (("payouts", "record_payout"), ("prize_outcomes", "forfeit")):
        node = source("judging/" + module + ".py", function)
        assert calls(node, "admit_capabilities")[0].lineno < calls(node, "read_key")[0].lineno


def test_tree_search_additional_owner_commands_recheck_addressed_metadata_before_receipts():
    admission = source("hackathons/admission_transactions.py", "command")
    checks = calls(admission, "owner_standing")
    assert [ast.unparse(c.args[0]) for c in checks] == ["event", "fresh", "locked"]
    predicate = next(n for n in admission.body if isinstance(n, ast.FunctionDef) and n.name == "revalidate")
    assert [ast.unparse(arg) for arg in calls(predicate, "owner_standing")[0].args] == [
        "fresh", "live", "action", "data"]
    assert checks[0].lineno < calls(admission, "write_boundary")[0].lineno
    assert checks[-1].lineno < calls(admission, "receipt_model.objects.filter")[0].lineno
    stages = source("staged_forms/transactions.py", "command")
    checks = calls(stages, "admit_owner")
    assert len(checks) == 3
    owner = next(n for n in stages.body if isinstance(n, ast.FunctionDef) and n.name == "admit_owner")
    assert [ast.unparse(arg) for arg in calls(owner, "owner_subject")[0].args] == ["event", "actor", "action"]
    predicate = next(n for n in stages.body if isinstance(n, ast.FunctionDef) and n.name == "revalidate")
    callback = calls(predicate, "admit_owner")[0]
    early, locked = [check for check in checks if check is not callback]
    assert early.lineno < calls(stages, "prepared_keys")[0].lineno
    assert calls(stages, "lock_authority")[0].lineno < locked.lineno < calls(stages, "EventCommandReceipt.objects.filter")[0].lineno
    for name in ("grant_command", "revoke_command"):
        node = source("judging/sponsor_consent_workflow.py", name)
        gate = next(n for n in node.body if isinstance(n, ast.FunctionDef) and n.name == "gate")
        expected_call = "runtime().require_subject_owner" if name == "grant_command" else "ParticipantSponsorResumeConsent.objects.filter"
        assert calls(gate, expected_call)
        assert {k.arg: ast.unparse(k.value) for k in calls(node, "mutation")[0].keywords}["gate"] == "gate"


def test_owner_mutation_census_has_an_explicit_owner_predicate_at_every_entry():
    observed = set()
    for path in EVENTS.rglob("*.py"):
        if "migrations" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        for function in (n for n in tree.body if isinstance(n, ast.FunctionDef)):
            for node in calls(function, "mutation"):
                keywords = {k.arg: ast.unparse(k.value) for k in node.keywords}
                if keywords.get("owner") == "True":
                    observed.add((path.relative_to(EVENTS).as_posix(), function.name))
                    assert keywords.get("gate") not in (None, "None"), (path, function.name)
    assert observed == {("judging/" + module + ".py", function) for module, function in OWNER_GATES} | {
        ("judging/prize_claims.py", "_finance_mutation"),
        ("judging/prize_claims.py", "_member_mutation"),
        ("judging/sponsor_consent_workflow.py", "grant_command"),
        ("judging/sponsor_consent_workflow.py", "revoke_command"),
        ("judging/peoples_choice_votes.py", "cast"),
        ("submissions/gallery_consent_workflow.py", "grant"),
        ("submissions/gallery_consent_workflow.py", "withdraw"),
    }

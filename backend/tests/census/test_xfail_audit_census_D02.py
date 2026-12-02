"""Round 5: only a reviewed product defect may carry a D02 expected failure."""
import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.area_api_contract
HERE = Path(__file__).parent
DEFECTS = {
    "CENSUS-D02-20": {
        "test": "test_stage_draft_identical_retry_preserves_the_first_status_and_effects",
        "product": "apps/events/staged_forms/views_member.py:98",
        "fix": "StageDraftView first returns 201, but ctx.replay returns the same reference with default 200. "
               "Replay the original 201 as well as its resource body without another draft-created audit.",
    },
    "CENSUS-D02-18": {
        "test": "test_registration_create_changed_answer_under_the_same_key_is_a_typed_conflict",
        "product": "apps/events/serializers_registration_form.py:31",
        "fix": "Retain keyed canonical intent for public/collaborative registration as well as staff; "
               "compare before consent-repair replay, returning 409 idempotency_conflict for changed answers.",
    },
    "CENSUS-D02-19": {
        "test": "test_station_changed_checkin_subject_under_the_same_operation_is_a_typed_conflict",
        "conflict_test": "test_offline_sync_changed_item_under_a_used_operation_is_a_typed_conflict",
        "product": "apps/events/services_checkin_sync.py:148",
        "fix": "Bind successful check-in operations to canonical subject/time and admitted source; "
               "different intent in that same local authority returns 409 operation_conflict. "
               "Preserve uniform cross-tenant UUID collision handling without reading another tenant.",
    },
    "CENSUS-D02-15": {
        "test": "test_preview_changed_intent_under_the_same_key_is_an_exact_conflict",
        "product": "apps/events/hackathons/views_decisions.py:35",
        "fix": "DecisionPreviewView, AssignmentPreviewView and ResultsPreview accept keyed intent but never compare it. "
               "Keep the exact successful preview and enforce a canonical digest conflict under the same key (595.1).",
    },
    "CENSUS-D02-16": {
        "test": "test_loan_repair_changed_note_under_the_same_line_is_a_typed_conflict",
        "product": "apps/maintenance/repairs/loan_handoff.py:92",
        "fix": "Compare the canonical handoff note before replaying an existing return-line issue; "
               "a different note under the line's natural key must be 409 operation_conflict (595.1).",
    },
    "CENSUS-D02-17": {
        "test": "test_prize_reveal_changed_reason_under_the_same_key_is_a_typed_conflict",
        "product": "apps/events/judging/prize_claims.py:242",
        "fix": "Bind a disclosure operation key to the claim/version/reason before releasing private details; "
               "changed reason is 409 idempotency_conflict without disclosure or audit. Keep the per-release audit.",
    },
    "CENSUS-D02-6": {
        "test": "test_telegram_technician_start_redelivery_is_an_exact_noop",
        "product": "apps/maintenance/repairs/optin.py:98",
        "fix": "Under the contact lock, same-code/same-chat replay must preserve consent time, "
               "avoid save/audit and bind the proof against another chat.",
    },
    "CENSUS-D02-10": {
        "test": "test_offline_decision_changed_under_the_same_key_is_a_typed_conflict",
        "product": "apps/devices/services_adapter_offline.py:171",
        "fix": "On the adapter_access_log operation-id IntegrityError, load the prior AdapterAccessLog and compare "
               "(binding, allowed, reason, credential/member, decided_at) with the item; equal stays 'duplicate', "
               "different raises AdapterError('operation_conflict', status_code=409) as services_adapter_status._append does.",
    },
    "CENSUS-D02-11": {
        "test": "test_agent_report_retry_returns_the_same_job_and_audits_once",
        "product": "apps/devices/services_integration_reports.py:69",
        "fix": "Have _attach/_terminal report whether THIS call created the run or claimed the terminal report; "
               "an identical retry that returns the live job or the already-claimed report returns it without "
               "_audit_applied (and without re-running on_agent_report).",
    },
}


def dotted(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return dotted(node.value) + "." + node.attr
    return ""


def test_every_owned_xfail_is_strict_narrow_and_has_a_product_fix():
    files = sorted(HERE.glob("*D02*.py")) + sorted((HERE / "adapters").glob("d02*.py"))
    found = {}
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        for call in (node for node in ast.walk(tree) if isinstance(node, ast.Call)):
            name = dotted(call.func)
            assert name not in {"pytest.xfail", "pytest.skip", "pytest.mark.skip", "pytest.mark.skipif"}, (
                path.name, call.lineno, "D02 gaps must fail honestly")
            if name != "pytest.mark.xfail":
                continue
            options = {kw.arg: kw.value for kw in call.keywords}
            assert isinstance(options.get("strict"), ast.Constant) and options["strict"].value is True
            assert dotted(options.get("raises")) == "ReplayMismatch"
            assert isinstance(options.get("reason"), ast.Constant)
            reason = options["reason"].value
            defect_id = reason.partition(":")[0]
            assert defect_id in DEFECTS, (path.name, call.lineno, reason)
            entry = DEFECTS[defect_id]
            path_name, line = entry["product"].rsplit(":", 1)
            product = HERE.parents[1] / path_name
            assert int(line) <= len(product.read_text(encoding="utf-8-sig").splitlines())
            assert entry["fix"].strip()
            owners = [node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
                      and any(call in ast.walk(decorator) for decorator in node.decorator_list)]
            allowed = {entry["test"]} | ({entry["conflict_test"]} if "conflict_test" in entry else set())
            assert len(owners) == 1 and owners[0] in allowed
            owner = (path.name, owners[0])
            assert owner not in found.setdefault(defect_id, set()), "Duplicate marker on the same proof"
            found[defect_id].add(owner)
    # CENSUS-D02-9 was fixed in CX11a fix pass 41: its marker is gone and the test is the regression.
    assert found == {
        "CENSUS-D02-20": {("test_stage_draft_census_D02.py", DEFECTS["CENSUS-D02-20"]["test"])},
        "CENSUS-D02-6": {("test_webhooks_census_D02.py", DEFECTS["CENSUS-D02-6"]["test"])},
        "CENSUS-D02-15": {("test_previews_census_D02.py", DEFECTS["CENSUS-D02-15"]["test"])},
        "CENSUS-D02-16": {("test_loan_repairs_census_D02.py", DEFECTS["CENSUS-D02-16"]["test"])},
        "CENSUS-D02-17": {("test_prize_reveal_census_D02.py", DEFECTS["CENSUS-D02-17"]["test"])},
        "CENSUS-D02-18": {("test_registration_create_census_D02.py", DEFECTS["CENSUS-D02-18"]["test"])},
        "CENSUS-D02-19": {
            ("test_station_replay_census_D02.py", DEFECTS["CENSUS-D02-19"]["test"]),
            ("test_checkin_sync_census_D02.py", DEFECTS["CENSUS-D02-19"]["conflict_test"]),
        },
    }

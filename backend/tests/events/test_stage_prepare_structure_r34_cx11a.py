"""Structural closure covers the actual independently preparing response engine."""
import ast
from copy import deepcopy

import pytest

from tests.events.preparation_inventory_r16 import source
from tests.events.test_owner_predicates_structure_r33_cx11a import admission_failures, nested
from tests.events.test_prize_owner_structure_r32_cx11a import calls

pytestmark = pytest.mark.area_events


def predicate_failures(node):
    predicate = nested(node, "revalidate")
    text = ast.unparse(predicate)
    expected = ("if response.pk is not None:", "live = fresh_actor(actor)",
        "owner_subject(fresh, live, f'stage_response.read:{response.pk}')",
        "owner_admission(fresh, live, virtual=True)", "return source_admission(fresh)")
    return [part for part in expected if part not in text]


def test_response_prepare_closes_live_owner_and_inherited_source_admission_before_any_preparation():
    node = source("staged_forms/response_workflow.py", "prepare")
    assert admission_failures(source("staged_forms/transactions.py", "owner_admission")) == []
    assert predicate_failures(node) == []
    for name in ("fresh_actor", "owner_subject", "owner_admission", "source_admission"):
        mutant = deepcopy(node)
        call = calls(nested(mutant, "revalidate"), name)[0]
        call.func = ast.Name(id="incomplete_admission", ctx=ast.Load())
        assert predicate_failures(mutant)
    predicate = nested(node, "revalidate")
    assert calls(predicate, "fresh_actor")[0].lineno < calls(predicate, "owner_subject")[0].lineno
    assert calls(predicate, "owner_subject")[0].lineno < calls(predicate, "owner_admission")[0].lineno
    boundary = calls(node, "admit_capabilities")[0]
    assert {k.arg: ast.unparse(k.value) for k in boundary.keywords} == {
        "revalidate": "revalidate", "actor": "actor", "context": "{**context, 'subject': subject}"}
    assert calls(node, "revalidate")[0].lineno < calls(node, "require_module")[0].lineno < boundary.lineno
    for name in ("schema_context", "validate_submission", "prepare_saved_detail_intent"):
        assert boundary.lineno < calls(node, name)[0].lineno
    # Inline creates a new subject: it must inherit admission without looking up
    # a persisted response that does not exist yet.
    inline = next((n for n in predicate.body if isinstance(n, ast.If)), None)
    assert inline is not None
    assert calls(inline, "owner_subject") and calls(inline, "owner_admission")
    assert isinstance(predicate.body[-1], ast.Return)


def test_staff_download_union_precedes_private_asset_module_and_revision_and_streams_repeat_it():
    node = source("staged_forms/upload_reads.py", "authorize")
    admission = next(n for n in calls(node, "require") if ast.unparse(n.args[0]) == "finance or organizer")
    for name in ("StageFormAsset.objects.select_related", "require_module", "binding", "selected_snapshot"):
        assert admission.lineno < calls(node, name)[0].lineno
    text = ast.unparse(node)
    assert "rbac.can(actor, rbac.Action.VIEW_FINANCE, event.makerspace_id)" in text
    assert "rbac.can(actor, rbac.Action.VIEW_AUDIT, event.makerspace_id)" in text
    assert "event_authority.can(actor, event, 'manage_registrations')" in text
    assert "actor.native_device_session = is_native_session(request.user)" in text
    assert "'finance_required'" in text and "'audit_required'" in text
    download = source("staged_forms/upload_reads.py", "download")
    stream = calls(download, "stream_private")[0]
    callback = next(k.value for k in stream.keywords if k.arg == "authorize")
    assert ast.unparse(callback) == "lambda: authorize(request, **kwargs)"

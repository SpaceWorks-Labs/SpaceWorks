"""Audited payee disclosure preserves every row except the exact per-release audit (round 7, like 595.2).

``payee_workflow.reveal`` stores a command receipt holding references and the request digest only (never the
routing details): each actual release is still reauthorised and re-audited, so the proof is the exact repeated
answer plus exactly one new disclosure audit row, and a changed reason under the same key is a 409.
"""
import pytest

from apps.audit.models import AuditLog
from tests.census.adapters.d02_dispatch import prepare
from tests.census.defects_census_D02 import replay_assertion
from tests.census.effects_census_D02 import unchanged
from tests.census.input_inventory_census_D09 import operations
from tests.census.test_factory_census_D02 import factory_case_world  # noqa: F401
from tests.census.fixtures_census_D02 import no_network  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_payments, pytest.mark.area_audit]
FINANCE = "apps.payments.event_payouts.views_finance.RevealPayeeView"
MEMBER = "apps.payments.event_payouts.views_member.MemberPayeeRevealView"
CASES = {"apps.payments.event_payouts.views_finance.RevealPayeeView:POST": ("same", "changed"),
         "apps.payments.event_payouts.views_member.MemberPayeeRevealView:POST": ("same", "changed")}
OWNERS = pytest.mark.parametrize("owner", [FINANCE, MEMBER])


def _command(owner, world):
    operation = next(op for op in operations() if op.view_key == owner and op.method == "POST")
    command = prepare(operation, world, "browser")
    return command, command.changed({"reason_code": "routing_recheck"})


def _first(owner, world):
    command, different = _command(owner, world)
    first = command.send()
    assert (first.status_code, first.data.get("code")) == (200, None), first.data
    assert set(first.data) == {"payee_revision_id", "details"} and first.data["details"], first.data
    return command, different, first


@OWNERS
def test_payee_reveal_retry_preserves_the_answer_with_one_exact_disclosure_audit(owner, factory_case_world):
    command, _different, first = _first(owner, factory_case_world)
    before = command.effects()
    audits = {row["id"]: row for row in AuditLog.objects.values()}
    retry = command.send()
    assert (retry.status_code, retry.data) == (200, first.data)
    after = command.effects()
    current = {row["id"]: row for row in AuditLog.objects.values()}
    assert {pk: current[pk] for pk in audits} == audits
    added = [row for pk, row in current.items() if pk not in audits]
    assert len(added) == 1
    row = added[0]
    assert (row["action"], row["makerspace_id"], row["target_id"]) == (
        "finance.event_payout.payee_revealed", factory_case_world.space.pk, first.data["payee_revision_id"])
    assert row["meta"]["payee_revision_id"] == first.data["payee_revision_id"]
    assert (row["meta"]["purpose"], row["meta"]["reason_code"]) == ("verify_routing", command.body["reason_code"])
    assert before.observed_at <= row["created_at"] <= after.observed_at
    assert after.keys() == before.keys()
    assert {key: value for key, value in after.items() if key != "audit.AuditLog"} == {
        key: value for key, value in before.items() if key != "audit.AuditLog"}
    assert after.callbacks == before.callbacks


@OWNERS
def test_payee_reveal_changed_reason_under_the_same_key_is_a_typed_conflict(owner, factory_case_world):
    _command_, different, first = _first(owner, factory_case_world)
    assert first.status_code == 200
    before = _command_.effects()
    refused = different.send()
    with replay_assertion():
        assert (refused.status_code, refused.data.get("code")) == (409, "idempotency_conflict")
        unchanged(before)

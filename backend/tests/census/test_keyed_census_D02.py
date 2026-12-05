"""Round 6: the generic keyed-receipt oracle is derived from source, never guessed."""
import ast

import pytest

from tests.census.adapters.d02_contracts import receipt_contract
from tests.census.adapters.d02_keyed import KeyedReceiptContract, keyed_contract
from tests.census.source_census_D02 import index

pytestmark = pytest.mark.area_api_contract

EXPECTED = {
    # writer view -> (receipt model, key field, conflict code, implementing file)
    "apps.events.hackathons.views_team_commands.CancelView:POST": (
        "events.EventCommandReceipt", "operation_uuid", "idempotency_conflict", "apps/events/hackathons/admission_transactions.py"),
    "apps.event_reimbursements.views_member.ClaimSubmitView:POST": (
        "events.EventCommandReceipt", "operation_uuid", "idempotency_conflict", "apps/event_reimbursements/transactions.py"),
    "apps.accounts.saved_details.views.ResumeCreateView:POST": (
        "accounts.SavedDetailCommandReceipt", "operation_uuid", "idempotency_conflict", "apps/accounts/saved_details/commands.py"),
    "apps.events.submissions.views_projects.ProjectCommandView:POST": (
        "events.EventCommandReceipt", "operation_uuid", "idempotency_conflict", "apps/events/submissions/workflow.py"),
    "apps.organizations.member_leave.MemberOrganizationLeaveView:POST": (
        "organizations.OrganizationLeaveReceipt", "operation_id", "idempotency_conflict", "apps/organizations/member_leave.py"),
}


@pytest.mark.parametrize("key", sorted(EXPECTED))
def test_keyed_writers_resolve_their_exact_receipt_conflict_and_409(key):
    owner, method = key.rsplit(":", 1)
    contract = receipt_contract(owner, method)
    model, field, code, path = EXPECTED[key]
    assert isinstance(contract, KeyedReceiptContract)
    assert (contract.key_field, contract.conflict_status, contract.conflict_code) == (field, 409, code)
    assert contract.source.startswith(path + ":")
    from django.apps import apps
    assert apps.get_model(contract.model)._meta.label == model



def test_a_key_lookup_without_a_stored_fact_comparison_is_not_a_replay_contract():
    # Synthetic functions resolved in member_leave's own import namespace.
    source = index()
    module = "apps.organizations.member_leave"
    text = "\n".join((
        "def leave(operation_id, expected_version):",
        "    receipt = OrganizationLeaveReceipt.objects.filter(operation_id=operation_id).first()",
        "    if receipt:",
        "        raise LeaveConflict('idempotency_conflict', 'x')", ""))
    assert keyed_contract(source, module, ast.parse(text).body[0]) is None
    stored = text.replace("if receipt:", "if receipt.expected_version != expected_version:")
    found = keyed_contract(source, module, ast.parse(stored).body[0])
    assert (found.model, found.key_field, found.conflict_code, found.conflict_status) == (
        "organizations.OrganizationLeaveReceipt", "operation_id", "idempotency_conflict", 409)


def _receipt_world(actor=7, event=11):
    from types import SimpleNamespace
    return SimpleNamespace(actor=SimpleNamespace(pk=actor), space=SimpleNamespace(pk=3),
                           objects={"event": SimpleNamespace(pk=event)})


def _event_receipt(**changes):
    from uuid import uuid4
    from apps.events.models_commands import EventCommandReceipt
    values = {"event_id": 11, "actor_id": 7, "operation_uuid": uuid4(), "request_sha256": "a" * 64,
              "response_reference": {"id": 5, "version": 2}}
    return EventCommandReceipt(**{**values, **changes})


def test_keyed_receipt_oracle_binds_the_caller_and_the_stored_fact():
    # Review R1 finding 1: the oracle must be able to fail.
    contract = KeyedReceiptContract("events.EventCommandReceipt", "operation_uuid", 409, "idempotency_conflict", "x")
    contract.assert_result(_event_receipt(), {"id": 5, "version": 2}, 200, _receipt_world())
    failing = (
        (_event_receipt(actor_id=8), {"id": 5}),               # another actor's receipt
        (_event_receipt(event_id=12), {"id": 5}),              # another event's receipt
        (_event_receipt(request_sha256=""), {"id": 5}),        # no stored digest
        (_event_receipt(request_sha256="not-a-digest"), {"id": 5}),
        (_event_receipt(), {"id": 6}),                          # stored result is not this response
        (_event_receipt(), {"id": 5, "version": 3}),
    )
    for receipt, data in failing:
        with pytest.raises(AssertionError):
            contract.assert_result(receipt, data, 200, _receipt_world())


@pytest.mark.parametrize("stored", [None, {}, {"state": "ready"}, {"version": 2},
                                  {"kind": "team", "status": 200}, {"kind": "team", "id": 5}])
def test_missing_receipt_result_identity_is_an_unsupported_gap(stored):
    from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
    contract = KeyedReceiptContract("events.EventCommandReceipt", "operation_uuid", 409, "idempotency_conflict", "x")
    with pytest.raises(UnsupportedAdapter):
        contract.assert_result(_event_receipt(response_reference=stored), {"id": 5, "version": 2}, 200, _receipt_world())


@pytest.mark.parametrize("key,stored", [("job_id", {"job_id": "job-1", "state": "queued"}),
                                      ("asset_id", {"asset_id": "asset-1"})])
def test_saved_details_result_identity_must_match(key, stored):
    from tests.census.adapters.d02_keyed import assert_reference
    assert_reference("accounts.SavedDetailCommandReceipt", stored, dict(stored), 200)
    with pytest.raises(AssertionError):
        assert_reference("accounts.SavedDetailCommandReceipt", stored, {**stored, key: "other"}, 200)
    with pytest.raises(AssertionError):
        assert_reference("accounts.SavedDetailCommandReceipt", stored, {}, 200)


def test_stored_http_status_must_match_the_result():
    from tests.census.adapters.d02_keyed import assert_reference
    with pytest.raises(AssertionError):
        assert_reference("events.EventCommandReceipt", {"id": 5, "kind": "team", "status": 201}, {"id": 5}, 200)


def test_stored_intent_is_certified_only_for_a_single_input_writer():
    # Review R1 finding 2: a multi-field writer comparing only expected_version
    # would replay a changed other field; it must not be certified.
    from types import SimpleNamespace
    from rest_framework import serializers
    from tests.census.adapters.d02_keyed_intent import require_single_intent
    from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter

    class Single(serializers.Serializer):
        operation_id = serializers.UUIDField()
        expected_version = serializers.IntegerField()
        state = serializers.CharField(read_only=True)

    class Multi(Single):
        note = serializers.CharField()

    contract = KeyedReceiptContract("organizations.OrganizationLeaveReceipt", "operation_id", 409,
                                    "idempotency_conflict", "x", stored_field="expected_version")
    request = lambda cls: SimpleNamespace(prepared=SimpleNamespace(serializer=cls()))  # noqa: E731
    require_single_intent(request(Single), contract)
    with pytest.raises(UnsupportedAdapter, match="multi-field body"):
        require_single_intent(request(Multi), contract)
    # A whole-body digest is unaffected by the single-input rule.
    require_single_intent(request(Multi), KeyedReceiptContract(
        "events.EventCommandReceipt", "operation_uuid", 409, "idempotency_conflict", "x"))
    found = receipt_contract("apps.organizations.member_leave.MemberOrganizationLeaveView", "POST")
    assert found.stored_field == "expected_version"


def test_submissions_port_requires_the_installed_provider_to_inherit_receipts():
    # Review R1 finding 9: an override on ProgrammeBoundary must refuse the port proof.
    from tests.census.adapters import d02_keyed
    source = index()
    function = ast.parse("def f(port):\n    port.receipt(event_id=1, actor_id=2, operation_id=3, digest=4)\n").body[0]
    module = "apps.events.submissions.workflow"
    assert d02_keyed.port_receipt_contract(source, module, function) is not None
    key = d02_keyed.RUNTIME + ".ProgrammeBoundary"
    original = source.symbols[key]
    for name in ("receipt", "store_receipt"):
        override = ast.parse(f"class ProgrammeBoundary(ProgrammeReceipts):\n    def {name}(self, **kw):\n        return None\n").body[0]
        source.symbols[key] = override
        try:
            assert d02_keyed.port_receipt_contract(source, module, function) is None
        finally:
            source.symbols[key] = original

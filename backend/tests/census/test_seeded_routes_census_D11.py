"""Reuse reviewed CX11B subjects and independent exact domain/action expectations.

The fixture is constructed once per operation, then reused for refusal and success.
Committed setup releases source-gate locks before dispatch and permits real
finance-key preparation. No domain or authorization double is used.
"""
import pytest

from apps.audit.models import AuditLog
from tests.census.audit_contract_census_D11 import assert_delta, audit_rows
from tests.event_reimbursements.conftest import make_world  # noqa: F401
from tests.events.conftest import event_test_host  # noqa: F401
from tests.modules.switch_matrix_object_contracts_rest import OPERATIONS, keys_for
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_additional_support import send
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes, switch, world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_audit]
WRITES = tuple(op for op in OPERATIONS if op.method not in {"GET", "HEAD", "OPTIONS"})

# A POST can be a resolver without changing domain state. This is the only
# seeded write-method contract whose successful audit delta is intentionally empty.
EXEMPTIONS = {
    ("admin-booking-arrival-resolve", "POST"):
        "Validates an arrival credential and returns a preview; confirmation is a separate command.",
}


def parameters():
    return [pytest.param(op, id=op.method + ":" + op.name,
                         marks=pytest.mark.django_db(transaction=True)
                         if op.seed == "outside_transaction" or op.target == "reimbursement"
                         else ()) for op in WRITES]


def expected_result(op, body, objects, response, reimbursement):
    if reimbursement is not None:
        check, expected, prefix = reimbursement
        assert prefix is None, "A namespace filter would hide cross-module audit writes"
        check(response)
        return list(expected)
    if op.target in {"job", "machine_batch", "session", "machine_type", "material", "supervised", "use"}:
        from tests.modules.test_switch_matrix_objects_rest_machine_results import machine_result as result
    elif op.target in {"schedule", "machine", "vendor", "tobuy", "machine_tobuy", "incident", "incident_action"}:
        from tests.modules.test_switch_matrix_objects_rest_folded_results import folded_result as result
    else:
        from tests.modules.test_switch_matrix_objects_rest_booking_results import booking_result as result
    return list(result(op, body, objects, response))


@pytest.mark.parametrize("operation", parameters())
@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_each_seeded_write_refuses_silently_then_emits_the_complete_action_set(
    operation, native, make_world, monkeypatch,
):
    op = operation
    if op.name == "admin-booking-broadcast-queue":
        from django.conf import settings
        monkeypatch.setattr(settings, "CLOUD_TASK_PROFILE", "brokerless")
    if op.target == "reimbursement":
        from tests.modules.test_switch_matrix_objects_rest_reimbursement_support import reimbursement_world
        prepared = reimbursement_world(op, native, make_world, monkeypatch)
    else:
        prepared = world(op, native)
    space, client, objects, url, body = prepared
    key = keys_for(op)[0]
    original = switch(space, key)
    before = list(AuditLog.objects.order_by("pk").values())
    with no_domain_writes():
        response = send(client, op, url, body)
    code = dict(op.off_codes).get(key, op.feature_code if "." in key else op.module_code)
    assert response_pair(response) == (404, code), getattr(response, "data", None)
    assert list(AuditLog.objects.order_by("pk").values()) == before
    switch(space, key, original=original)

    reimbursement = None
    if op.target == "reimbursement":
        from tests.event_reimbursements.effects_cx11b_g5 import assertions
        reimbursement = assertions(op, objects, body)
    baseline = audit_rows()
    response = send(client, op, url, body)
    assert response_pair(response) == (op.status, op.code), getattr(response, "data", None)
    assert 200 <= op.status < 300, "A negative on-state case cannot prove successful audit behavior"
    expected = expected_result(op, body, objects, response, reimbursement)
    assert bool(expected) == ((op.name, op.method) not in EXEMPTIONS)
    assert_delta(baseline, expected)

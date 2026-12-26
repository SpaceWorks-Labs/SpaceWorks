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


# The notification worker runs eagerly after commit, so a decision also audits what it queued and delivered:
# one `notification.email_accepted` per delivered recipient email (and, for the two booking issue routes, two
# `notification.intent_created` first), after the operation's own rows. Measured per route in ib1r-9; the exact
# delta stays strict, so a changed fan-out fails here instead of being filtered out.
ACCEPTED, INTENT = "notification.email_accepted", "notification.intent_created"
NOTICES = {
    **{"admin-booking-" + edge: (ACCEPTED,) for edge in ("approve", "reject", "cancel", "complete", "no-show", "restore", "time-edit")},
    "admin-booking-arrival-reverse": (INTENT, INTENT, ACCEPTED),
    "admin-booking-issue-resolve": (INTENT, INTENT, ACCEPTED),
    "admin-space-organization-booking": (ACCEPTED,),
    "admin-recurring-bookings": (ACCEPTED, ACCEPTED),
    "admin-machine-job-quote": (ACCEPTED,),
    "admin-machine-job-request-changes": (ACCEPTED,),
    "admin-machine-job-uncollected": (ACCEPTED,),
    "admin-machine-job-batch-start": (ACCEPTED, ACCEPTED),
    "admin-machine-job-batch-complete": (ACCEPTED, ACCEPTED),
    "admin-machine-service-request-accept": (ACCEPTED, ACCEPTED),
    **{"admin-machine-service-request-" + edge: (ACCEPTED,) for edge in ("cancel", "collect", "complete", "fail", "reject", "start")},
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
    return [*result(op, body, objects, response), *NOTICES.get(op.name, ())]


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
    retained_finance = op.name == "admin-event-reimbursement-claim-extend"
    key = "events" if retained_finance else keys_for(op)[0]
    original = switch(space, key)
    before = list(AuditLog.objects.order_by("pk").values())
    with no_domain_writes():
        response = send(client, op, url, body)
    code = dict(op.off_codes).get(key, op.feature_code if "." in key else op.module_code)
    assert response_pair(response) == (404, code), getattr(response, "data", None)
    assert list(AuditLog.objects.order_by("pk").values()) == before
    switch(space, key, original=original)
    if retained_finance:
        # The existing claim can still be extended by finance when intake is closed.
        switch(space, "event_reimbursements")

    reimbursement = None
    if op.target == "reimbursement":
        from tests.event_reimbursements.effects_cx11b_g5 import assertions
        reimbursement = assertions(op, objects, body, silenced=retained_finance)  # no notice while the area is off
    baseline = audit_rows()
    response = send(client, op, url, body)
    assert response_pair(response) == (op.status, op.code), getattr(response, "data", None)
    assert 200 <= op.status < 300, "A negative on-state case cannot prove successful audit behavior"
    expected = expected_result(op, body, objects, response, reimbursement)
    assert bool(expected) == ((op.name, op.method) not in EXEMPTIONS)
    assert_delta(baseline, expected)

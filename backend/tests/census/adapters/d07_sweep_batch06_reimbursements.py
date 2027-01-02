"""Reimbursement commands against the canonical programme, request and claim chain."""
from uuid import UUID, uuid4

from tests.census.adapters import d02b_chain as chain, d02b_requests as requests, d02b_values as values


PREFIX = "admin-event-reimbursement-"
CASES = {
    *((PREFIX + name, "POST") for name in (
        "attendance-attest", "claim-correct-decision", "claim-extend", "crew-pool", "direct-booking",
        "direct-booking-cancel", "receipt-override", "staff-claim")),
    (PREFIX + "programme", "PATCH"),
}


def command(op, world):
    # 1290 sweep: pair the live selector with its own CAS revisions, receipt allocations and deadline; backend/apps/event_reimbursements/views_admin.py:28-31,91-158 and claim_commands.py:15-58,64-134
    from tests.census.adapters.d07_reimbursement_rows import reimbursement_rows

    action = op.bare_name.removeprefix(PREFIX)
    event = world.objects["event"]
    bindings = {"pk": event.pk}
    if action in {"direct-booking", "direct-booking-cancel"}:
        if action == "direct-booking":
            row = requests.second_request(world)
            body = values.direct_booking(world)
        else:
            row = requests.booked(world)
            body = values.direct_booking_cancel(world)
        bindings["request_id"] = row.pk
    elif action in {"programme", "crew-pool", "staff-claim"}:
        rows = reimbursement_rows(world)
        row = rows["programme"]
        if action == "programme":
            body = values.programme_patch(world)
        elif action == "crew-pool":
            body = {"expected_version": 0, "initial_total_minor": 10000}
        else:
            # 1290 sweep: file for a live registered beneficiary who has no claim yet; backend/apps/event_reimbursements/staff_claims.py:26-65
            from apps.events.services import register
            from tests.census.adapters.d07_sweep_batch06_events import member

            with chain.boundary(world):
                row = register(event, member=member(world, "staff-claim"), actor=world.actor, staff_registration=True)
            assert row.status == "registered"
            body = {**values.staff_claim(world), "beneficiary_registration_id": row.pk}
    else:
        if action == "attendance-attest":
            chain.attended(world)
            body = values.claim_attest(world)
        elif action == "claim-correct-decision":
            chain.decided(world)
            body = values.correct_decision(world)
        elif action == "receipt-override":
            chain.drafted(world)
            body = values.receipt_override(world)
        else:
            chain.chain(world)
            body = values.claim_extend(world)
        row = world.objects["claim"]
        bindings["claim_id"] = row.pk
    return bindings, {"operation_id": str(uuid4()), **body}, row


def assert_control(op, response, witness):
    # 1290 sweep: assert the command result points to the addressed reimbursement or its new child; backend/apps/event_reimbursements/claim_commands.py:35-62,134-143, staff_claims.py:62-73 and pools.py:50-59
    if (op.bare_name, op.method) not in CASES:
        return
    action = op.bare_name.removeprefix(PREFIX)
    data = response.data
    if action == "staff-claim":
        assert data["id"] > 0 and UUID(data["uuid"]).version == 4
        assert (data["state"], data["version"]) == ("requested", 1)
    else:
        assert data["id"] == witness.pk
    if action == "attendance-attest":
        assert data["attestation_id"] > 0 and data["attendance_revision"] > 0
    elif action == "claim-extend":
        assert data["due_revision"] == witness.due_revision + 1
    elif action == "crew-pool":
        assert data["pool_id"] > 0 and data["pool_version"] == 1
    elif action == "receipt-override":
        assert data["override_id"] and data["receipt_use_version"] > 1
    elif action == "claim-correct-decision":
        assert (data["state"], data["decision_sequence"]) == ("approved", 2)
    elif action == "programme":
        assert data["version"] == witness.version + 1
    elif action == "direct-booking":
        assert data["state"] == "awarded" and data["ledger_entry_id"] > 0
    elif action == "direct-booking-cancel":
        assert data["state"] == "declined" and data["award_version"] > 1

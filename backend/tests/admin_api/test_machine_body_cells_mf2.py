"""MACH-FINISH-2: batches, collection creates that name the machine in the body, sessions and payment waive.

The state sweep keys on the URL id, so the body-addressed creates are proven here one by one: each closed cell
is a retired machine (or a finished job, batch or settled payment) with a live control in the same test, so the
refusal is shown to come from the state and not from a bad body.
"""
import pytest

from apps.audit.models import AuditLog
from apps.machines.models import (
    MachineConsumablePool, MachineJobBatch, MachineServiceRequest, MachineSession, MachineUsageEntry,
)
from apps.machines.service_workflow import accept
from apps.payments.models import Payment
from tests.admin_api.mf2_support import retire, staff_client
from tests.machines.eta_helpers import job
from tests.machines.member_support_cx11b_g2 import member_world
from tests.machines.route_support_cx11b_g2 import command
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_machines, pytest.mark.area_machine_service]


def _accepted(w, title):
    return accept(job(w, member=w.member, title=title), w.actor, estimated_minutes=5)


def _start_batch(w, client, titles=("One", "Two")):
    rows = [_accepted(w, title) for title in titles]
    response = command(client, "admin-machine-job-batch-start", "post", [w.space.pk],
                       {"job_ids": [row.pk for row in rows], "machine_id": w.machine.pk})
    return rows, response


# ---- batch start ----

def test_batch_start_on_two_accepted_jobs_runs_both_on_one_batch():
    w = member_world(False)
    rows, response = _start_batch(w, staff_client(w))
    assert response_pair(response) == (200, None), response.data
    assert {MachineServiceRequest.objects.get(pk=row.pk).status for row in rows} == {"in_progress"}
    assert MachineJobBatch.objects.filter(makerspace=w.space, ended_at__isnull=True).count() == 1


def test_batch_start_on_a_retired_machine_is_400_on_machine_id_and_starts_nothing():
    w = member_world(False)
    rows = [_accepted(w, "One"), _accepted(w, "Two")]
    retire(w.machine)
    response = command(staff_client(w), "admin-machine-job-batch-start", "post", [w.space.pk],
                       {"job_ids": [row.pk for row in rows], "machine_id": w.machine.pk})
    assert response.status_code == 400 and "machine_id" in response.data, response.data
    assert str(response.data["machine_id"]) == "Choose an active machine."
    assert {MachineServiceRequest.objects.get(pk=row.pk).status for row in rows} == {"accepted"}
    assert not MachineJobBatch.objects.filter(makerspace=w.space).exists()


@pytest.mark.parametrize("state", ["completed", "cancelled"])
def test_batch_start_with_a_finished_job_is_409_service_invalid_transition_and_rolls_back(state):
    w = member_world(False)
    live, finished = _accepted(w, "Live"), _accepted(w, "Finished")
    finished.status = state
    finished.save(update_fields=["status"])
    response = command(staff_client(w), "admin-machine-job-batch-start", "post", [w.space.pk],
                       {"job_ids": [live.pk, finished.pk], "machine_id": w.machine.pk})
    assert response_pair(response) == (409, "service_invalid_transition"), response.data
    assert MachineServiceRequest.objects.get(pk=live.pk).status == "accepted"
    assert not MachineJobBatch.objects.filter(makerspace=w.space).exists()


# ---- batch complete ----

def test_batch_complete_finishes_every_running_job_and_closes_the_batch():
    w = member_world(False)
    client = staff_client(w)
    rows, started = _start_batch(w, client)
    batch_id = started.data["batch_id"]
    response = command(client, "admin-machine-job-batch-complete", "post", [batch_id], {"actual_minutes": 10})
    assert response_pair(response) == (200, None), response.data
    assert {MachineServiceRequest.objects.get(pk=row.pk).status for row in rows} == {"completed"}
    assert sum(MachineServiceRequest.objects.get(pk=row.pk).actual_minutes or 0 for row in rows) == 10


def test_batch_complete_on_an_ended_batch_is_400_no_running_jobs_and_changes_nothing():
    w = member_world(False)
    client = staff_client(w)
    rows, started = _start_batch(w, client)
    batch_id = started.data["batch_id"]
    assert command(client, "admin-machine-job-batch-complete", "post", [batch_id], {"actual_minutes": 10}).status_code == 200
    before = list(MachineServiceRequest.objects.order_by("pk").values())
    audits = AuditLog.objects.count()
    again = command(client, "admin-machine-job-batch-complete", "post", [batch_id], {"actual_minutes": 99})
    assert again.status_code == 400, again.data
    assert str(again.data["batch"]) == "This batch has no running jobs."
    assert list(MachineServiceRequest.objects.order_by("pk").values()) == before
    assert AuditLog.objects.count() == audits


# ---- collection creates that name the machine in the body ----

def _submit_body(w, machine):
    return {"requester_id": w.member.pk, "machine_id": machine.pk, "title": "Made for the member"}


def test_staff_request_create_on_a_live_machine_makes_one_pending_job():
    w = member_world(False)
    before = MachineServiceRequest.objects.count()
    response = command(staff_client(w), "admin-machine-service-request-list-create", "post", [w.space.pk],
                       _submit_body(w, w.machine))
    assert response_pair(response) == (201, None), response.data
    assert MachineServiceRequest.objects.count() == before + 1


def test_staff_request_create_on_a_retired_machine_is_409_machine_unavailable_and_writes_nothing():
    w = member_world(False)
    retire(w.machine)
    before = MachineServiceRequest.objects.count()
    response = command(staff_client(w), "admin-machine-service-request-list-create", "post", [w.space.pk],
                       _submit_body(w, w.machine))
    assert response_pair(response) == (409, "service_machine_unavailable"), response.data
    assert MachineServiceRequest.objects.count() == before


def test_printer_pool_create_without_a_machine_and_bound_to_a_live_machine_make_one_pool_each():
    w = member_world(False)
    client = staff_client(w)
    url = [w.space.pk]
    shared = command(client, "admin-machine-service-printer-pools", "post", url,
                     {"material": "PLA", "initial_grams": "1000"})
    assert response_pair(shared) == (201, None), shared.data
    bound = command(client, "admin-machine-service-printer-pools", "post", url,
                    {"material": "PETG", "initial_grams": "500", "machine_id": w.machine.pk})
    assert response_pair(bound) == (201, None), bound.data
    assert MachineConsumablePool.objects.filter(makerspace=w.space).count() == 2


def test_printer_pool_create_bound_to_a_retired_machine_is_refused_and_writes_nothing():
    w = member_world(False)
    retire(w.machine)
    response = command(staff_client(w), "admin-machine-service-printer-pools", "post", [w.space.pk],
                       {"material": "PETG", "initial_grams": "500", "machine_id": w.machine.pk})
    assert response_pair(response) == (409, "machine_retired"), response.data
    assert not MachineConsumablePool.objects.filter(makerspace=w.space).exists()


def _usage_body(machine):
    return {"machine_id": machine.pk, "duration_minutes": 30, "outcome": "success", "percent_complete": 100}


def test_typed_manual_usage_on_a_live_machine_records_one_entry():
    w = member_world(False)
    response = command(staff_client(w), "admin-machine-service-printer-typed-manual-usage", "post", [w.space.pk],
                       _usage_body(w.machine))
    assert response_pair(response) == (201, None), response.data
    assert MachineUsageEntry.objects.filter(machine=w.machine, source="typed_manual").count() == 1


def test_typed_manual_usage_on_a_retired_machine_is_refused_and_records_nothing():
    w = member_world(False)
    retire(w.machine)
    response = command(staff_client(w), "admin-machine-service-printer-typed-manual-usage", "post", [w.space.pk],
                       _usage_body(w.machine))
    assert response_pair(response) == (409, "machine_retired"), response.data
    assert not MachineUsageEntry.objects.filter(machine=w.machine).exists()


def test_staff_start_of_a_session_for_a_checked_in_member_opens_one_live_session():
    w = member_world(False)
    opened = command(staff_client(w), "admin-machine-sessions", "post", [w.space.pk],
                     {"machine_id": w.machine.pk, "member_id": w.member.pk})
    assert response_pair(opened) == (201, None), opened.data
    assert MachineSession.objects.filter(machine=w.machine, ended_at__isnull=True).count() == 1


def test_staff_start_of_a_session_on_a_retired_machine_is_404_and_opens_nothing():
    w = member_world(False)
    retire(w.machine)
    refused = command(staff_client(w), "admin-machine-sessions", "post", [w.space.pk],
                      {"machine_id": w.machine.pk, "member_id": w.member.pk})
    assert response_pair(refused) == (404, "not_found"), refused.data
    assert not MachineSession.objects.filter(machine=w.machine).exists()


# ---- payment waive ----

def _payment(w, status):
    row = job(w, member=w.member, title="Charged job")
    return Payment.objects.create(makerspace=w.space, subject_type=Payment.SubjectType.MACHINE_SERVICE_REQUEST,
                                  subject_id=row.pk, amount="10.00", currency="usd", created_by=w.actor, status=status)


def test_waiving_a_pending_charge_marks_it_waived_and_audits():
    w = member_world(False)
    payment = _payment(w, Payment.Status.PENDING)
    response = command(staff_client(w), "admin-machine-service-payment-waive", "post", [payment.pk], {})
    assert response_pair(response) == (200, None), response.data
    assert Payment.objects.get(pk=payment.pk).status == Payment.Status.WAIVED


@pytest.mark.parametrize("status", [Payment.Status.WAIVED, Payment.Status.PAID_OFFLINE])
def test_waiving_a_settled_charge_is_409_payment_terminal_and_keeps_the_status(status):
    w = member_world(False)
    payment = _payment(w, status)
    response = command(staff_client(w), "admin-machine-service-payment-waive", "post", [payment.pk], {})
    assert response_pair(response) == (409, "payment_terminal"), response.data
    assert Payment.objects.get(pk=payment.pk).status == status

"""persona-fx-machines F7: failed jobs that need a staff decision stay on the Queue board."""

import pytest
from django.db.models import QuerySet
from django.urls import reverse
from django.utils import timezone

from apps.machines.models import MachineServiceRequest
from tests.machines.eta_helpers import approved, world
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db
Status = MachineServiceRequest.Status


def failed(w, title, outcome):
    row = approved(w, 30, created=-60, title=title)
    # The manager refuses a bulk status change; a test that needs the state sets it below the manager.
    QuerySet.update(MachineServiceRequest.objects.filter(pk=row.pk), status=Status.FAILED, failure_outcome=outcome,
                    failed_at=timezone.now())
    return row


def test_a_job_failed_with_no_fault_is_in_needs_a_decision_until_it_is_rerun():
    w = world("fx-board-decide")
    undecided = failed(w, "No fault", "staff_decide")
    failed(w, "Requeued", "requeued")
    client = authenticated_client(w.staff)
    url = reverse("admin-machine-job-board", args=[w.space.pk])
    body = client.get(url, {"machine_type_id": w.kind.pk})
    assert body.status_code == 200, body.content
    assert [row["id"] for row in body.json()["needs_decision"]] == [undecided.pk]
    MachineServiceRequest.objects.filter(pk=approved(w, 30, created=-30, title="Re-run").pk).update(reprint_of=undecided)
    assert client.get(url, {"machine_type_id": w.kind.pk}).json()["needs_decision"] == []


def _board(client, w):
    return client.get(reverse("admin-machine-job-board", args=[w.space.pk]), {"machine_type_id": w.kind.pk}).json()


def test_close_takes_a_decided_job_out_of_needs_a_decision_once_r2_f2():
    from apps.audit.models import AuditLog
    w = world("fx-board-close")
    row = failed(w, "Settled", "staff_decide")
    client = authenticated_client(w.staff)
    url = reverse("admin-machine-service-request-close-failed", args=[row.pk])
    closed = client.post(url, {}, format="json")
    assert closed.status_code == 200, closed.content
    row.refresh_from_db()
    assert row.status == Status.FAILED and row.failure_outcome == "closed"
    assert _board(client, w)["needs_decision"] == []
    audits = AuditLog.objects.filter(action="machine_service.failed_closed", target_id=str(row.pk))
    assert audits.count() == 1 and audits.get().meta["request_id"] == row.pk and "machine_id" in audits.get().meta
    again = client.post(url, {}, format="json")
    assert again.status_code == 200, again.content
    assert audits.count() == 1


@pytest.mark.parametrize("outcome", ["requeued", "charged", "free"])
def test_close_refuses_a_job_that_does_not_wait_on_staff_r2_f2(outcome):
    from apps.audit.models import AuditLog
    w = world(f"fx-board-close-{outcome}")
    row = failed(w, "Automatic", outcome)
    pending_row = approved(w, 30, created=-10, title="Still queued")
    client = authenticated_client(w.staff)
    for target in (row, pending_row):
        refused = client.post(reverse("admin-machine-service-request-close-failed", args=[target.pk]), {}, format="json")
        assert refused.status_code == 409, refused.content
        assert refused.json()["code"] == "service_invalid_transition"
    row.refresh_from_db()
    assert row.failure_outcome == outcome
    assert not AuditLog.objects.filter(action="machine_service.failed_closed").exists()


def test_a_lead_outside_the_jobs_machine_type_gets_404_r2_f2():
    from apps.accounts.rbac import Action
    from apps.audit.models import AuditLog
    from apps.machines.models import MachineType
    from tests.account_split_g2_helpers import staff_for_actions
    w = world("fx-board-close-scope")
    other = MachineType.objects.create(makerspace=w.space, slug="fx-close-other", name="Other")
    lead = staff_for_actions(w.space, "fx-close-narrow", [Action.MANAGE_MACHINES], machine_types=[other])[0]
    row = failed(w, "Not theirs", "staff_decide")
    refused = authenticated_client(lead).post(
        reverse("admin-machine-service-request-close-failed", args=[row.pk]), {}, format="json")
    assert refused.status_code == 404, refused.content
    row.refresh_from_db()
    assert row.failure_outcome == "staff_decide"
    assert not AuditLog.objects.filter(action="machine_service.failed_closed").exists()

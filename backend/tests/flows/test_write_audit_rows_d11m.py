"""D11: three staff writes over HTTP, each with its effect, its one audit row and a refusal that writes nothing."""
import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.machines import service_workflow_review as review
from apps.machines.models import MachineServiceRequest, MakerspaceMachineTypePolicy
from apps.maintenance.repairs import services_issues
from tests.devices.printer_helpers import printer_case, result_payload, signed_post
from tests.machines.eta_helpers import job, owner
from tests.maintenance.l16_helpers import world as repair_world
from tests.money_modes.helpers import FREE, OFFLINE, set_mode
from tests.money_modes.test_machines_modes import machine_world
from tests.return_helpers import authenticated_client, make_member, make_space

pytestmark = pytest.mark.django_db


def _approved_quote(slug, monkeypatch):
    """A prepaid quote the member approved while charges were on; no charge row ever landed."""
    w, _ = machine_world(slug, OFFLINE, monkeypatch)
    MakerspaceMachineTypePolicy.objects.create(makerspace=w.space, machine_type=w.kind, payment_timing="prepay")
    row = review.send_quote(job(w, member=owner(f"{slug}-m")), w.staff, estimated_minutes=15)
    MachineServiceRequest.objects.filter(pk=row.pk).update(quote_approved_at=timezone.now())
    return w, row, reverse("admin-machine-job-queue-now", args=[row.pk])


def _queued(row):
    return AuditLog.objects.filter(action="machine_service.prepaid_queued", target_id=str(row.pk))


def test_queue_now_queues_a_free_approved_job_and_audits_the_staff_member(monkeypatch):
    w, row, url = _approved_quote("d11m-queue", monkeypatch)
    set_mode(w.space, "machines", FREE)
    answer = authenticated_client(w.staff).post(url, {}, format="json")
    assert (answer.status_code, answer.data["status"]) == (200, "accepted"), answer.data
    row.refresh_from_db()
    assert row.status == "accepted"
    entry = _queued(row).get()
    assert (entry.actor_id, entry.makerspace_id, entry.meta["free"]) == (w.staff.pk, w.space.pk, True)


def test_queue_now_leaves_an_unpaid_job_waiting_and_refuses_staff_elsewhere(monkeypatch):
    w, row, url = _approved_quote("d11m-wait", monkeypatch)
    waiting = authenticated_client(w.staff).post(url, {}, format="json")
    assert (waiting.status_code, waiting.data["status"]) == (200, "quoted"), waiting.data
    set_mode(w.space, "machines", FREE)  # now it could queue: only the refusal below holds it back
    away = make_member("d11m-wait-away", make_space("d11m-wait-away"))
    assert authenticated_client(away).post(url, {}, format="json").status_code == 404
    long = authenticated_client(w.staff).post(url, {"free_reason": "x" * 501}, format="json")
    assert long.status_code == 400 and long.data["free_reason"][0].code == "max_length"
    row.refresh_from_db()
    assert row.status == "quoted" and not _queued(row).exists()


def test_issue_start_moves_the_issue_and_audits_once():
    w = repair_world("d11m-issue")
    issue = services_issues.open_issue(w.manager, w.space, subject_type="machine", subject=w.machine, title="Broken",
                                       description="Does not start")
    url = reverse("admin-issue-start", args=[issue.pk])
    assert authenticated_client(w.im).post(url, {}, format="json").status_code == 404
    extra = authenticated_client(w.manager).post(url, {"state": "fixed"}, format="json")
    assert extra.status_code == 400 and "state" in extra.data
    assert not AuditLog.objects.filter(action="repair.started").exists()
    started = authenticated_client(w.manager).post(url, {}, format="json")
    assert (started.status_code, started.data["state"]) == (200, "in_progress"), started.data
    again = authenticated_client(w.manager).post(url, {}, format="json")
    assert again.status_code == 409
    issue.refresh_from_db()
    entry = AuditLog.objects.get(action="repair.started")
    assert issue.state == "in_progress"
    assert (entry.actor_id, entry.makerspace_id, entry.meta["issue_id"]) == (w.manager.pk, w.space.pk, issue.pk)


@pytest.mark.django_db(transaction=True)
def test_printer_job_apply_over_http_applies_a_reviewed_report_once():
    case = printer_case("d11m-apply", leased=True)
    url = reverse("devices:admin-printer-job-apply", args=[case["job"].pk])
    applied = AuditLog.objects.filter(action="devices.printer_result_applied")
    early = case["client"].post(url, {}, format="json")
    assert (early.status_code, early.data["code"]) == (409, "printer_conflict"), early.data
    assert not applied.exists()
    reported = signed_post(case, reverse("devices:device-printer-job-result", args=[case["job"].pk]), result_payload(case))
    assert (reported.status_code, reported.data["state"]) == (200, "needs_review"), reported.data
    for body in ({"waive_material": "perhaps"}, {"unknown": True}):
        assert case["client"].post(url, body, format="json").status_code == 400
    assert not applied.exists()
    for _ in range(2):  # a second press answers the same and writes nothing more
        answer = case["client"].post(url, {}, format="json")
        assert (answer.status_code, answer.data["state"]) == (200, "applied"), answer.data
    case["request"].refresh_from_db()
    assert case["request"].status == "completed"
    assert (applied.get().actor_id, applied.get().meta["service_request_id"]) == (case["actor"].pk, case["request"].pk)

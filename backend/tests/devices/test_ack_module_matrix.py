"""Signed ACK behavior by command kind and delivery state."""
from uuid import uuid4

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.devices.models import LabelPrintResult, PrinterJob
from apps.devices.services_commands import lease_command
from tests.devices.helpers_labels import adapter_label_case, label_case, signed_call
from tests.devices.printer_helpers import printer_case, result_payload, signed_post
from tests.module_helpers import disable_module
from tests.parity_0120.adapter_api.test_job_dispatch import dispatched, report

pytestmark = pytest.mark.django_db

CONFLICT = (409, "printer_conflict", None)
HIDDEN = (404, "not_found", None)
STORED = (200, None, None)
NEW_ACK = (200, None, "devices.command_acknowledged")
LABEL_CANCELLED = (409, "printer_conflict", "devices.label_command_failed")
PRINTER_CANCELLED = (409, "printer_conflict", "devices.printer_job_cancelled")
LABEL_KINDS = ("label_print", "adapter_label")
ADAPTER_KINDS = ("adapter_label", "adapter_job")
WRONG_LEASE = "0" * 32
DELIVERY_SWITCH = {
    "label_print": "qr_print_batches",
    "adapter_label": "machines.integrations",
    "printer_job": "machine_service",
    "adapter_job": "machine_service",
}

# Each row gives the outcome with that kind's delivery switch enabled, then disabled.
ACK_MATRIX = (
    ("label_print", "undelivered", CONFLICT, CONFLICT),
    ("label_print", "leased", NEW_ACK, LABEL_CANCELLED),
    ("label_print", "acked", STORED, CONFLICT),
    ("label_print", "in-flight", STORED, CONFLICT),
    ("label_print", "terminal", STORED, CONFLICT),
    ("label_print", "terminal-failed", CONFLICT, CONFLICT),
    # 4b226822e services_commands.py:147-162 checks the lease before command state.
    ("adapter_label", "undelivered", CONFLICT, CONFLICT),
    # HEAD services_commands.py:147-182 accepted new ACKs with integrations off.
    ("adapter_label", "leased", NEW_ACK, HIDDEN),
    ("adapter_label", "acked", STORED, STORED),
    ("adapter_label", "in-flight", STORED, STORED),
    ("adapter_label", "terminal", STORED, STORED),
    ("adapter_label", "terminal-failed", CONFLICT, CONFLICT),
    ("printer_job", "undelivered", CONFLICT, CONFLICT),
    ("printer_job", "leased", NEW_ACK, PRINTER_CANCELLED),
    ("printer_job", "acked", STORED, STORED),
    ("printer_job", "in-flight", STORED, STORED),
    ("printer_job", "terminal", STORED, STORED),
    ("adapter_job", "undelivered", CONFLICT, HIDDEN),
    ("adapter_job", "leased", NEW_ACK, HIDDEN),
    ("adapter_job", "acked", STORED, HIDDEN),
    ("adapter_job", "in-flight", STORED, HIDDEN),
    ("adapter_job", "terminal", STORED, HIDDEN),
)


def prepare_ack(kind, stage):
    slug = f"ack-{kind.replace('_', '-')}-{stage}"
    if kind in LABEL_KINDS:
        case = adapter_label_case(slug) if kind == "adapter_label" else label_case(slug, sent=True)
        target = case["label"]
    elif kind == "printer_job":
        case = printer_case(slug)
        target = case["job"]
    else:
        case = dispatched(slug)
        target = PrinterJob.objects.get(pk=case["job_id"])

    token = WRONG_LEASE
    if kind == "adapter_job":
        def send(pk, lease_token):
            return case["sim"].post(f"jobs/{pk}/ack", {"lease_token": lease_token, "external_job_id": "vendor-1"})

        ack_id = target.pk
        if stage != "undelivered":
            leased = case["sim"].post("jobs/lease")
            assert (leased.status_code, leased.data.get("code")) == (200, None)
            assert leased.data["job"]["job_id"] == str(target.pk)
            token = leased.data["job"]["lease_token"]
    else:
        def send(pk, lease_token):
            path = reverse("devices:device-command-ack", args=[pk])
            return signed_post(case, path, {"lease_token": lease_token})

        ack_id = target.command_id
        if stage != "undelivered":
            lease = lease_command(case["principal"])
            assert lease["command_id"] == target.command_id
            token = lease["lease_token"]

    def acknowledge(*, pk=ack_id, lease_token=token):
        return send(pk, lease_token)

    first = None
    if stage not in ("undelivered", "leased"):
        first = acknowledge()
        assert (first.status_code, first.data.get("code"), first.data["status"]) == (200, None, "acknowledged")
    if stage == "in-flight":
        if kind in LABEL_KINDS:
            download = signed_call(case, "devices:device-label-command-content", method="GET")
            assert (download.status_code, download["Content-Type"]) == (200, "application/zip")
        elif kind == "adapter_job":
            progress = case["sim"].post(f"jobs/{target.pk}/progress", {"progress_percent": 25})
            assert (progress.status_code, progress.data.get("code")) == (200, None)
        else:
            telemetry = signed_post(case, reverse("devices:device-printer-job-telemetry", args=[target.pk]), {
                "external_job_id": target.external_job_id, "telemetry_state": "running", "progress_percent": 25,
            })
            assert (telemetry.status_code, telemetry.data.get("code")) == (200, None)
    if stage in ("terminal", "terminal-failed"):
        if kind in LABEL_KINDS:
            outcome, code = ("failed", "printer_error") if stage == "terminal-failed" else ("succeeded", "ok")
            result = signed_call(case, "devices:device-label-command-result", body={
                "operation_id": str(uuid4()), "outcome": outcome, "result_code": code,
            })
            assert (result.status_code, result.data.get("code"), result.data["response_result"]) == (200, None, outcome)
        else:
            if kind == "adapter_job":
                _, result = report(case, {"job_id": target.pk})
            else:
                path = reverse("devices:device-printer-job-result", args=[target.pk])
                result = signed_post(case, path, result_payload(case))
            assert (result.status_code, result.data.get("code")) == (200, None)
    return case["space"], target, acknowledge, first


@pytest.mark.parametrize(("kind", "stage", "switch", "expected"), [
    pytest.param(kind, stage, switch, off if switch else enabled, id=f"{kind}-{stage}-{switch or 'enabled'}")
    for kind, stage, enabled, off in ACK_MATRIX
    for switch in (None, DELIVERY_SWITCH[kind], *(["machines.integrations"] if kind == "adapter_job" else []))
])
def test_signed_ack_module_matrix(kind, stage, switch, expected):
    space, target, acknowledge, first = prepare_ack(kind, stage)
    if switch:
        disable_module(space, switch)
    target.refresh_from_db()
    command = target.command
    model = type(target)
    target_rows = model.objects.filter(pk=target.pk)
    command_rows = type(command).objects.filter(pk=command.pk)
    before = (target_rows.values().get(), command_rows.values().get())
    logs = AuditLog.objects.filter(makerspace=space)
    old_ids = set(logs.values_list("pk", flat=True))

    if kind in ADAPTER_KINDS:
        refused = acknowledge(lease_token=WRONG_LEASE)
        missing = acknowledge(pk=uuid4(), lease_token=WRONG_LEASE)
        wrong = HIDDEN if kind == "adapter_job" and switch else CONFLICT
        assert (refused.status_code, refused.data.get("code")) == wrong[:2], refused.content
        assert (missing.status_code, missing.data.get("code")) == HIDDEN[:2], missing.content
        if wrong == HIDDEN:
            assert refused.content == missing.content
        assert (target_rows.values().get(), command_rows.values().get()) == before
        assert set(logs.values_list("pk", flat=True)) == old_ids

    status_code, code, action = expected
    response = acknowledge()
    assert (response.status_code, response.data.get("code")) == (status_code, code), response.content
    new_logs = list(logs.exclude(pk__in=old_ids))
    assert [row.action for row in new_logs] == ([action] if action else [])
    target.refresh_from_db()
    if action == "devices.command_acknowledged":
        assert target.command.status == response.data["status"] == "acknowledged"
        assert target.command.acknowledged_at is not None
    elif action:
        assert new_logs[0].meta["command_id"] == str(command.pk)
        assert (target.command.status, target.command.last_error_code, target.command.lease_token_digest) == (
            "cancelled", "target_unavailable", None,
        )
        if kind in LABEL_KINDS:
            assert (target.result, target.result_code) == ("failed", "target_unavailable")
        else:
            assert target.state == "cancelled"
    else:
        assert (target_rows.values().get(), command_rows.values().get()) == before
        if status_code == 200:
            assert response.content == first.content

    if kind in LABEL_KINDS and stage in ("terminal", "terminal-failed"):
        outcome = "failed" if stage == "terminal-failed" else "succeeded"
        assert list(LabelPrintResult.objects.filter(label_command=target).values_list("outcome", flat=True)) == [outcome]

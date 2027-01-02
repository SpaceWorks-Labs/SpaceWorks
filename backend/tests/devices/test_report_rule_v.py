"""Every signed report validates fresh input before disclosing wider reservations."""
import json
from uuid import uuid4

import pytest
from django.db.models import QuerySet
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.devices.models import AdapterAccessLog, AdapterUsageLog, Device, LabelPrintResult, PrinterJob
from apps.devices.principal import DevicePrincipal
from apps.devices.services_commands import acknowledge, lease_command
from apps.devices.services_label_commands import create_label_command
from tests.census.effects_census_D02 import effects, fresh_nonce, unchanged
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.census.test_adapter_acks_census_D02 import (
    _hide_wider_claim, _live_adapter_session, _offline, _replace_binding, _reported, _usage,
)
from tests.census.test_device_results_census_D02 import _integrated, _start_terminal
from tests.devices.helpers import create_device, enroll, signed_headers
from tests.devices.helpers_labels import batch_fixture, label_case, signed_call
from tests.devices.sim_agent import started_request
from tests.test_machine_service_workflow import in_progress

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_devices, pytest.mark.area_audit]


def _rotate(case):
    grant = case["client"].post(reverse("devices:admin-device-enrollment-create", args=[case["device"].pk]))
    assert (grant.status_code, grant.data.get("code"), grant.data["purpose"]) == (201, None, "rotate")
    rotated, case["sim"].private, _public = enroll(grant.data)
    assert (rotated.status_code, rotated.data.get("code")) == (200, None)


def _printer_report(entry):
    case, _, send = _integrated(auto=True)
    original = _start_terminal(send)
    stored = send(original)
    assert (stored.status_code, stored.data.get("code")) == (200, None)
    if entry == "integration-session-recovery":
        space = case["space"]
        space.enabled_features = sorted(set(space.enabled_features) | {"machines.sessions"})
        space.save(update_fields=["enabled_features"])
    row = started_request(case)
    agent = case["agent"]
    if entry in ("integration-start", "integration-session-recovery"):
        # The same external run is reserved on a different request.
        def submit(run, malformed):
            extra = {"actual_minutes": 12} if malformed else {}
            return agent.report(row.pk, event="started", external_job_id=run, **extra)
        return submit, original["external_job_id"], "non_field_errors", "invalid"

    start = agent.report(row.pk, event="started", external_job_id="next-run")
    assert (start.status_code, start.data.get("code")) == (200, None)

    def submit(key, malformed):
        body = {**original, "external_job_id": "next-run", "operation_id": key}
        if malformed:
            body["actual_grams"] = "1.00"
        if entry == "integration-terminal":
            return agent.report(row.pk, **body)
        body["outcome"] = body.pop("event")
        return agent.post(f"/api/v1/device/printer-jobs/{start.data['id']}/result", body)

    assert row.run_consumable_pool_id is None
    return submit, original["operation_id"], None, "invalid"


def _next_adapter_report():
    from apps.devices.services_printer_apply import approve_report

    case, job, original = _reported()
    stored = case["sim"].post(f"jobs/{job['job_id']}/report", original)
    assert (stored.status_code, stored.data.get("code")) == (200, None)
    approved = approve_report(case["manager"], job["job_id"])
    assert approved.state == PrinterJob.State.APPLIED
    _rotate(case)
    row = in_progress(case["space"], actor=case["manager"], target=case["machine"])
    created = case["client"].post(reverse("devices:admin-adapter-job-create", args=[case["binding_id"]]),
                                  {"service_request_id": row.pk}, format="json")
    assert (created.status_code, created.data.get("code")) == (201, None)
    leased = case["sim"].post("jobs/lease")
    assert (leased.status_code, leased.data.get("code")) == (200, None)
    next_job = leased.data["job"]
    ack = case["sim"].post(f"jobs/{next_job['job_id']}/ack",
                           {"lease_token": next_job["lease_token"], "external_job_id": "next-run"})
    assert (ack.status_code, ack.data.get("code")) == (200, None)
    return case, row, next_job, original


def _adapter_report(*, profile=False):
    case, _row, next_job, original = _next_adapter_report()

    def submit(key, malformed):
        body = {**original, "operation_id": key}
        if malformed and profile:
            body["profile_consumptions"] = [{"key": "missing", "quantity": 1}]
        elif malformed:
            body["actual_minutes"] = -1
        return case["sim"].post(f"jobs/{next_job['job_id']}/report", body)

    code = "unknown_consumable_key" if profile else "invalid_payload"
    return submit, original["operation_id"], "code", code


def _label_result():
    case = label_case("rule-v-label", acknowledged=True)
    route = "devices:device-label-command-result"
    original = {"operation_id": str(uuid4()), "outcome": "succeeded", "result_code": "ok"}
    stored = signed_call(case, route, body=original)
    assert (stored.status_code, stored.data.get("code")) == (200, None)
    created = create_device(case["client"], case["space"], kind="label_printer", name="Other label printer")
    enrolled, private, _public = enroll(created["enrollment"])
    assert (enrolled.status_code, enrolled.data.get("code")) == (200, None)
    device = Device.objects.get(pk=created["device"]["id"])
    principal = DevicePrincipal.from_device(device)
    label, _ = create_label_command(case["actor"], batch_fixture(case["space"], case["actor"]).pk,
                                    device_id=device.pk, request_id=uuid4())
    lease = lease_command(principal)
    assert lease["label_command_id"] == label.pk
    acknowledge(principal, label.command_id, lease["lease_token"])
    other = {**case, "device": device, "private": private, "label": label}

    def submit(key, malformed):
        body = {**original, "operation_id": key}
        if malformed:
            del body["result_code"]
        return signed_call(other, route, body=body)

    return submit, original["operation_id"], "result_code", "required"


def _usage_report():
    case, body = _usage()
    _rotate(case)

    def submit(key, malformed):
        ended_at = body["started_at"] - 1 if malformed else body["ended_at"]
        return case["sim"].post("usage", {**body, "operation_id": key, "ended_at": ended_at})

    return submit, body["operation_id"], "code", "invalid_range"


def _offline_report(*, rotate=False):
    case, body = _offline()
    path = "access/offline-decisions"
    stored = case["sim"].post(path, {"decisions": [body]})
    assert (stored.status_code, stored.data.get("code")) == (200, None)
    if rotate:
        _rotate(case)
        binding = case["binding_id"]
    else:
        binding = _replace_binding(case, "access.cache")

    def submit(key, malformed):
        item = {**body, "binding_id": binding, "operation_id": key}
        if malformed:
            item["allowed"] = "yes"
        return case["sim"].post(path, {"decisions": [item]})

    return submit, body["operation_id"], "code", "invalid_payload"


def test_stop_report_for_a_previous_credential_matches_a_missing_session():
    from django.utils import timezone

    case, session = _live_adapter_session()
    stored = case["sim"].post(f"sessions/{session.pk}/stop", {"reason": "member"})
    assert (stored.status_code, stored.data.get("code")) == (200, None)
    _rotate(case)
    current = type(session).objects.create(
        makerspace=case["space"], machine=case["machine"], machine_type=case["machine"].machine_type,
        member_id=session.member_id, source="device", started_at=timezone.now(), device_job_ref=session.device_job_ref)
    before = effects(signed=True)
    invalid = case["sim"].post(f"sessions/{current.pk}/stop", {"reason": "invalid"})
    assert (invalid.status_code, invalid.data.get("code")) == (400, "invalid_payload")
    unchanged(before, signed=True)
    # 4b226822e services_adapter_sessions.py:83-95 validates before looking up the session.
    for reason, expected in (("invalid", (400, "invalid_payload")), ("member", (404, "not_found"))):
        _assert_refusal_pair(lambda key: case["sim"].post(f"sessions/{key}/stop", {"reason": reason}),
                             session.pk, current.pk + 1, *expected)


@pytest.mark.parametrize("entry", [
    "integration-start", "integration-terminal", "integration-session-recovery", "printer", "adapter-job",
    "adapter-job-profile", "label", "usage",
    "offline-removed-binding", "offline-rotated",
])
def test_malformed_report_cannot_distinguish_a_wider_reservation(entry):
    unused = str(uuid4())
    if entry.startswith("integration-") or entry == "printer":
        submit, reserved, field, code = _printer_report(entry)
    else:
        factory = {
            "adapter-job": _adapter_report, "adapter-job-profile": lambda: _adapter_report(profile=True),
            "label": _label_result, "usage": _usage_report,
            "offline-removed-binding": _offline_report, "offline-rotated": lambda: _offline_report(rotate=True),
        }[entry]
        submit, reserved, field, code = factory()
    _assert_malformed_pair(submit, reserved, unused, field, code, recorded=entry == "integration-terminal")
    before = effects(signed=True)
    refused = submit(reserved, False)
    expected = {
        "printer": (409, "printer_conflict"),
        "integration-terminal": (409, "printer_conflict"),
        "integration-start": (409, "job_conflict"),
        "integration-session-recovery": (409, "job_conflict"),
    }.get(entry, (404, "not_found"))
    assert (refused.status_code, refused.data.get("code")) == expected
    unchanged(before, signed=True)


def _error_code(response, field):
    if field == "code":
        return response.data["code"]
    return (response.data if field is None else response.data[field])[0].code


def _assert_malformed_pair(submit, reserved, unused, field, code, *, recorded=False):
    return _assert_error_pair(submit, reserved, unused, field, code, 400, recorded=recorded)


def _wrote_nothing(before, audits, *, recorded):
    """Nothing changed; `recorded`: the agent's refused report left its one refusal record and nothing else."""
    if not recorded:
        assert AuditLog.objects.count() == audits
        unchanged(before, signed=True)
        return None
    after = effects(signed=True)
    fresh_nonce(before, after)
    assert {label for label in before.keys() | after.keys() if before.get(label) != after.get(label)} == {"audit.AuditLog"}
    assert after.callbacks == before.callbacks
    assert AuditLog.objects.count() == audits + 1
    row = AuditLog.objects.latest("pk")
    assert row.action == "machine_service.agent_report_refused"
    return row.meta


def _assert_error_pair(submit, reserved, unused, field, code, status, *, recorded=False):
    results, records = [], []
    for key in (unused, reserved):
        before = effects(signed=True)
        audits = AuditLog.objects.count()
        refused = submit(key, True)
        assert (refused.status_code, _error_code(refused, field)) == (status, code)
        records.append(_wrote_nothing(before, audits, recorded=recorded))
        results.append(refused.content)
    assert results[0] == results[1]
    assert records[0] == records[1]  # the record cannot tell a reserved key from an unused one either
    return results[0]


@pytest.mark.parametrize("entry", ["printer", "integration-terminal", "integration-start", "label", "usage", "offline"])
def test_uniqueness_recovery_validates_before_concealing_an_out_of_scope_receipt(monkeypatch, entry):
    from apps.devices import services_adapter_offline, services_adapter_sessions, services_printer_reports
    from apps.devices.serializers_integrations import JobReportSerializer
    from apps.devices.serializers_labels import LabelResultSerializer

    factories = {"label": _label_result, "usage": _usage_report, "offline": _offline_report}
    submit, reserved, field, code = factories[entry]() if entry in factories else _printer_report(entry)
    before, audits = effects(signed=True), AuditLog.objects.count()
    ordinary = submit(str(uuid4()), True)
    assert (ordinary.status_code, _error_code(ordinary, field)) == (400, code)
    _wrote_nothing(before, audits, recorded=entry == "integration-terminal")

    # Simulate a body that reached the insert after an earlier valid read. The real
    # constraint rolls back the attempt, and recovery sees the original invalid body.
    validations = []
    model = {"label": LabelPrintResult, "usage": AdapterUsageLog, "offline": AdapterAccessLog}.get(entry, PrinterJob)
    _hide_wider_claim(monkeypatch, model)
    if entry in ("printer", "integration-terminal"):
        original = services_printer_reports.validate_measurements

        def validate(request, machine, payload=None, **_more):
            validations.append(True)
            return original(request, machine, {**payload, 'actual_grams': None} if len(validations) == 1 else payload, **_more)

        monkeypatch.setattr(services_printer_reports, "validate_measurements", validate)
    elif entry in ("label", "integration-start"):
        serializer = LabelResultSerializer if entry == "label" else JobReportSerializer
        original = serializer.to_internal_value

        def validate(instance, data):
            validations.append(True)
            if len(validations) == 1:
                data = ({**data, "result_code": "ok"} if entry == "label" else
                        {key: value for key, value in data.items() if key != "actual_minutes"})
            return original(instance, data)

        monkeypatch.setattr(serializer, "to_internal_value", validate)
    elif entry == "offline":
        original = services_adapter_offline.check

        def validate(schema, data, **kwargs):
            if schema is services_adapter_offline.OFFLINE_DECISION:
                validations.append(True)
                if len(validations) == 1:
                    data = {**data, "allowed": False}
            return original(schema, data, **kwargs)

        monkeypatch.setattr(services_adapter_offline, "check", validate)
        original_create = QuerySet.create

        def create(queryset, **values):
            if queryset.model is AdapterAccessLog:
                values["allowed"] = False
            return original_create(queryset, **values)

        monkeypatch.setattr(QuerySet, "create", create)
    else:
        original = services_adapter_sessions._usage_intent

        def validate(binding, body):
            validations.append(True)
            if len(validations) == 1:
                body = {**body, "ended_at": body["started_at"]}
            return original(binding, body)

        monkeypatch.setattr(services_adapter_sessions, "_usage_intent", validate)

    before = effects(signed=True)
    audits = AuditLog.objects.count()
    recovered = submit(reserved, True)
    assert (recovered.status_code, _error_code(recovered, field), recovered.content) == (400, code, ordinary.content)
    assert len(validations) == 2
    _wrote_nothing(before, audits, recorded=entry.startswith("integration-"))


def test_nonce_from_a_previous_credential_cannot_change_malformed_report_response():
    from apps.devices.protocol import b64url_encode
    from tests.parity_0120.adapter_api.adapter_case import BASE

    case, body = _usage()
    body = {**body, "operation_id": str(uuid4()), "ended_at": body["started_at"] - 1}
    target = BASE + "usage"
    raw = json.dumps(body, separators=(",", ":")).encode()
    nonce = b64url_encode(uuid4().bytes)

    def submit(nonce_value):
        case["device"].refresh_from_db()
        headers = signed_headers(case["device"].pk, case["device"].key_version, case["sim"].private,
                                 target=target, body=raw, nonce=nonce_value)
        return case["sim"].client.post(target, raw, content_type="application/json", **headers)

    before = effects(signed=True)
    original = submit(nonce)
    assert (original.status_code, original.data.get("code")) == (400, "invalid_range")
    unchanged(before, signed=True)
    _rotate(case)
    before = effects(signed=True)
    fresh = submit(None)
    assert (fresh.status_code, fresh.data.get("code"), fresh.content) == (400, "invalid_range", original.content)
    unchanged(before, signed=True)
    before = effects(signed=True)
    previous_credential = submit(nonce)
    assert (previous_credential.status_code, previous_credential.data.get("code"), previous_credential.content) == (
        400, "invalid_range", fresh.content)
    unchanged(before, signed=True)

    # Once the nonce is reserved in the current credential, transport refuses
    # it before dispatch, so even the nonce table stays unchanged.
    before = effects()
    replayed_nonce = submit(nonce)
    assert (replayed_nonce.status_code, replayed_nonce.data.get("code")) == (401, "authentication_failed")
    unchanged(before)


def test_offline_decisions_repeat_within_one_batch_after_credential_rotation():
    case, item = _offline()
    _rotate(case)
    path = "access/offline-decisions"
    # 4b226822e services_adapter_offline.py:152-163 detects repeats inside the batch.
    stored = {"operation_id": item["operation_id"], "result": "stored"}
    duplicate = {**stored, "result": "duplicate"}
    body = {"decisions": [item, item]}
    first = case["sim"].post(path, body)
    assert (first.status_code, first.data.get("code"), first.data) == (200, None, {"results": [stored, duplicate]})
    assert AdapterAccessLog.objects.filter(operation_id=item["operation_id"]).count() == 1
    before = effects(signed=True)
    retry = case["sim"].post(path, body)
    assert (retry.status_code, retry.data.get("code"), retry.data) == (200, None, {"results": [duplicate, duplicate]})
    unchanged(before, signed=True)


def _assert_refusal_pair(submit, target, absent, status=404, code="not_found", *, field="code", recorded=False):
    responses, records = [], []
    for pk in (absent, target):
        before, audits = effects(signed=True), AuditLog.objects.count()
        response = submit(pk)
        assert (response.status_code, _error_code(response, field)) == (status, code)
        records.append(_wrote_nothing(before, audits, recorded=recorded))
        responses.append(response.content)
    assert responses[0] == responses[1]
    assert records[0] == records[1]


def test_invalid_integration_start_cannot_disclose_another_adapters_live_dispatch():
    from apps.devices.services_adapter_admin import bind
    from apps.devices.services_adapter_jobs import create_job

    case, row, send = _integrated()
    body = {"event": "started", "external_job_id": "printer-run", "actual_minutes": 12}
    before = effects(signed=True)
    ordinary = send(body)
    assert (ordinary.status_code, _error_code(ordinary, "non_field_errors")) == (400, "invalid")
    unchanged(before, signed=True)

    created = create_device(case["client"], case["space"], kind="adapter", name="Dispatch adapter")
    enrolled, _private, _public = enroll(created["enrollment"])
    assert (enrolled.status_code, enrolled.data.get("code")) == (200, None)
    adapter = Device.objects.get(pk=created["device"]["id"])
    binding = bind(case["actor"], adapter, target_type="machine", machine_id=case["machine"].pk,
                   capabilities=("job.dispatch",))
    dispatch = create_job(case["actor"], binding.pk, row.pk)
    assert (dispatch.state, dispatch.device_id) == ("awaiting", adapter.pk)
    before = effects(signed=True)
    refused = send(body)
    assert (refused.status_code, _error_code(refused, "non_field_errors"), refused.content) == (
        400, "invalid", ordinary.content)
    unchanged(before, signed=True)


@pytest.mark.parametrize("target", ["printer", "adapter-dispatch", "adapter-session"])
def test_target_from_a_recreated_same_machine_binding_matches_missing(target):
    from apps.devices.models import AdapterBinding
    from apps.devices.services_adapter_admin import bind, unbind
    from apps.devices.services_printer_bindings import create_binding, delete_binding

    if target == "printer":
        case, _row, send = _integrated(auto=True)
        body = _start_terminal(send)
        job = PrinterJob.objects.get(device=case["device"], external_job_id=body["external_job_id"])
        body["outcome"] = body.pop("event")
        post = lambda pk, data: case["agent"].post(f"/api/v1/device/printer-jobs/{pk}/result", data)
        stored = post(job.pk, body)
        assert (stored.status_code, stored.data.get("code"), stored.data["state"]) == (200, None, "applied")
        delete_binding(case["actor"], case["binding"].pk)
        replacement = create_binding(case["actor"], case["space"].pk, device_id=case["device"].pk,
                                     machine_id=case["machine"].pk)
        assert replacement.pk != case["binding"].pk
        for data in (body, {**body, "operation_id": str(uuid4())}):
            _assert_refusal_pair(lambda pk: post(pk, data), job.pk, uuid4())
        # 4b226822e services_printer_reports.py:44-53 validates fresh result fields first.
        _assert_refusal_pair(lambda pk: post(pk, {**body, "actual_minutes": -1}), job.pk, uuid4(),
                             400, "min_value", field="actual_minutes")
        return

    if target == "adapter-dispatch":
        case, job, body = _reported()
        submit = lambda pk: case["sim"].post(f"jobs/{pk}/report", body)
        old, absent = job["job_id"], uuid4()
    else:
        case, session = _live_adapter_session()
        submit = lambda pk: case["sim"].post(f"sessions/{pk}/stop", {"reason": "invalid"})
        old, absent = session.pk, session.pk + 1
    binding = AdapterBinding.objects.get(pk=case["binding_id"])
    unbind(case["manager"], binding)
    replacement = bind(case["manager"], case["device"], target_type="machine", machine_id=case["machine"].pk,
                       capabilities=binding.capabilities)
    assert str(replacement.pk) != case["binding_id"]
    if target == "adapter-session":
        _assert_refusal_pair(submit, old, absent, 400, "invalid_payload")
    else:
        _assert_refusal_pair(submit, old, absent)


def test_integration_terminal_report_conceals_a_stale_run_on_the_same_request():
    from apps.devices.services_printer_bindings import create_binding, delete_binding

    case, row, send = _integrated()
    old = send({"event": "started", "external_job_id": "run-old"})
    assert (old.status_code, old.data.get("code"), old.data["state"]) == (200, None, "awaiting")
    delete_binding(case["actor"], case["binding"].pk)
    create_binding(case["actor"], case["space"].pk, device_id=case["device"].pk, machine_id=case["machine"].pk)
    row.refresh_from_db()
    assert row.status == "in_progress"
    new = send({"event": "started", "external_job_id": "run-new"})
    assert (new.status_code, new.data.get("code"), new.data["state"]) == (200, None, "awaiting")
    body = {"event": "completed", "operation_id": str(uuid4()), "actual_minutes": 12, "consumptions": []}
    def submit(run):
        return send({**body, "external_job_id": run})

    # 4b226822e services_integration_reports.py:141-148 returns this code for a missing run.
    _assert_refusal_pair(submit, "run-old", "run-missing", 409, "job_not_reported_started", recorded=True)
    current = submit("run-new")
    assert (current.status_code, current.data.get("code"), current.data["state"]) == (200, None, "needs_review")
    _assert_refusal_pair(submit, "run-old", "run-missing", 409, "job_not_reported_started", recorded=True)


def test_label_without_its_own_live_binding_matches_missing_after_validation():
    from apps.devices.models import AdapterCommand
    from apps.devices.services_adapter_admin import bind, unbind
    from apps.devices.services_adapter_commands import enqueue
    from tests.parity_0120.adapter_api.adapter_case import enable

    case = label_case("rule-v-adapter-label")
    enable(case["space"])
    created = create_device(case["client"], case["space"], kind="adapter", name="Label bridge")
    enrolled, private, _public = enroll(created["enrollment"])
    assert (enrolled.status_code, enrolled.data.get("code")) == (200, None)
    device = Device.objects.get(pk=created["device"]["id"])
    first = bind(case["actor"], device, target_type="space", target_id="first", capabilities=("label.print",))
    other = bind(case["actor"], device, target_type="space", target_id="other", capabilities=("label.print",))
    label, _ = create_label_command(case["actor"], case["batch"].pk, device_id=device.pk, request_id=uuid4())
    assert AdapterCommand.objects.get(device=device, params__label_command_id=str(label.pk)).binding_id == first.pk
    principal = DevicePrincipal.from_device(device)
    lease = lease_command(principal)
    assert lease["label_command_id"] == label.pk
    acknowledge(principal, label.command_id, lease["lease_token"])
    case.update(device=device, private=private, label=label)
    route = "devices:device-label-command-result"
    body = {"operation_id": str(uuid4()), "outcome": "succeeded", "result_code": "ok"}
    stored = signed_call(case, route, body=body)
    assert (stored.status_code, stored.data.get("code")) == (200, None)
    unbind(case["actor"], first)
    other.refresh_from_db()
    assert other.enabled and "label.print" in other.capabilities
    # 4b226822e views_labels.py:86-88 validates before invoking the result service.
    def submit(pk):
        return signed_call(case, route, pk=pk, body=body)

    _assert_refusal_pair(submit, label.pk, uuid4())
    del body["result_code"]
    _assert_refusal_pair(submit, label.pk, uuid4(), 400, "required", field="result_code")
    enqueue(case["actor"], other.pk, "label.print", "print", {"label_command_id": str(label.pk)})
    _assert_refusal_pair(submit, label.pk, uuid4(), 400, "required", field="result_code")


@pytest.mark.parametrize("code", ["consumable_recorder_not_allowed", "consumable_already_recorded"])
def test_profile_validation_precedes_wider_keys_in_initial_and_recovery_paths(monkeypatch, code):
    from apps.machines import consumable_usage
    from apps.machines.models_consumable_profiles import MachineTypeConsumable

    case, row, job, body = _next_adapter_report()
    existing = code == "consumable_already_recorded"
    definition = MachineTypeConsumable.objects.create(
        makerspace=case["space"], machine_type=consumable_usage.type_of(row), key="wire", name="Wire", unit="m",
        record_by=["staff", "adapter"] if existing else ["staff"])
    if existing:
        consumable_usage.record_actuals(row, case["manager"], [{"key": definition.key, "quantity": 2}], source="staff")
    body["profile_consumptions"] = [{"key": definition.key, "quantity": 1}]

    def submit(key, _malformed):
        return case["sim"].post(f"jobs/{job['job_id']}/report", {**body, "operation_id": key})

    reserved, unused = body["operation_id"], str(uuid4())
    status = 409 if existing else 400
    ordinary = _assert_error_pair(submit, reserved, unused, "code", code, status)

    # The insert loses the real unique-key race. Recovery must run the same
    # recorder and existing-actual checks against the original payload.
    original = consumable_usage.validate_actuals
    validations = []

    def validate(*args, **kwargs):
        validations.append(True)
        return [] if len(validations) == 1 else original(*args, **kwargs)

    monkeypatch.setattr(consumable_usage, "validate_actuals", validate)
    _hide_wider_claim(monkeypatch, PrinterJob)
    before = effects(signed=True)
    recovered = submit(reserved, True)
    assert (recovered.status_code, recovered.data.get("code"), recovered.content) == (status, code, ordinary)
    unchanged(before, signed=True)
    assert len(validations) == 2


@pytest.mark.parametrize("field,path", [("digest", "$.digest"),
                                        ("colour", "$.profile_consumptions[0].attributes.colour")])
def test_unstorable_report_text_has_the_same_field_error_for_every_key_and_after_rollback(monkeypatch, field, path):
    from django.db import IntegrityError

    from apps.devices import services_adapter_jobs, services_adapter_offline, services_printer_reports
    from apps.machines import consumable_usage
    from apps.machines.models_consumable_profiles import MachineTypeConsumable

    if field == "digest":
        case, original = _offline()
        route, service, model = "access/offline-decisions", services_adapter_offline, AdapterAccessLog
        first = case["sim"].post(route, {"decisions": [original]})
        assert (first.status_code, first.data.get("code")) == (200, None)
        binding = _replace_binding(case, "access.cache")

        def body_for(key, bad):
            return {"decisions": [{**original, "operation_id": key, "binding_id": binding,
                                   "digest": "a" * 63 + ("\x00" if bad else "a")}]}

        def corrupt(body):
            body["decisions"][0]["digest"] = "a" * 63 + "\x00"
    else:
        case, row, job, original = _next_adapter_report()
        route = f"jobs/{job['job_id']}/report"
        service, model = services_adapter_jobs, PrinterJob
        definition = MachineTypeConsumable.objects.create(
            makerspace=case["space"], machine_type=consumable_usage.type_of(row), key="wire", name="Wire",
            unit="m", record_by=["adapter"], attributes={"colour": []})

        def body_for(key, bad):
            entries = [{"key": definition.key, "quantity": 1, "attributes": {"colour": "blue\x00" if bad else "blue"}}]
            return {**original, "operation_id": key, "profile_consumptions": entries}

        def corrupt(body):
            body["profile_consumptions"][0]["attributes"]["colour"] = "blue\x00"

    def submit(key, bad):
        return case["sim"].post(route, body_for(key, bad))

    reserved = original["operation_id"]
    ordinary = _assert_malformed_pair(submit, reserved, str(uuid4()), "code", "invalid_payload")
    assert json.loads(ordinary)["errors"] == [f"{path}: null_characters_not_allowed"]

    bodies, collisions = [], []
    hook = "check_storage_envelope" if model is AdapterAccessLog else "check_storable"  # what reads the whole body first
    original_check = getattr(service, hook)

    def track_body(schema, data, **kwargs):
        bodies.append(data)
        return original_check(schema, data, **kwargs)

    def corrupt_on_collision(write):
        def wrapped(*args, **kwargs):
            try:
                return write(*args, **kwargs)
            except IntegrityError:
                collisions.append(True)
                corrupt(bodies[0])
                raise

        return wrapped

    monkeypatch.setattr(service, hook, track_body)
    if model is AdapterAccessLog:
        monkeypatch.setattr(QuerySet, "create", corrupt_on_collision(QuerySet.create))
    else:
        monkeypatch.setattr(services_printer_reports, "_write_claim",
                            corrupt_on_collision(services_printer_reports._write_claim))
    _hide_wider_claim(monkeypatch, model)
    before = effects(signed=True)
    recovered = submit(reserved, False)
    assert (recovered.status_code, recovered.data.get("code"), recovered.content) == (400, "invalid_payload", ordinary)
    assert len(collisions) == 1 and len(bodies) == 2
    unchanged(before, signed=True)

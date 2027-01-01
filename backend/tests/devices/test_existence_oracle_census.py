"""Compare hidden signed targets with each route's unknown-target response."""

import json
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta
from types import SimpleNamespace
from urllib.parse import urlencode
from uuid import uuid4

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.audit.services import record
from apps.devices import protocol, services_adapter_status
from apps.devices.adapter_access import AUDIO_SWITCH, DIAGNOSTICS_SWITCH
from apps.devices.models import (
    AdapterArtifact, AdapterBinding, AdapterCommand, AdapterConfigVersion, AdapterWatch,
    Device, DeviceCommand, LabelPrintCommand, LabelPrintResult, MachineTypeIntegration, PrinterDeviceBinding, PrinterJob,
)
from apps.devices.report_replay import binding_generation
from apps.devices.route_registry import DEVICE_ROUTES, DEVICE_SIGNATURE
from apps.devices.services_adapter_kiosk import KEY
from apps.ed25519 import encode_key, fingerprint_public_key, generate_keypair
from apps.machines.models import MachineServiceRequest, MachineSession, ServiceQueue
from apps.operations.models import QrPrintBatch
from config.throttles import FixedWindowRateThrottle
from tests.devices.census_support_cx9_wp2r3b import ROUTES, target
from tests.devices.helpers import signed_headers
from tests.devices.head_parity.cases import (
    ADDRESSED, EXCLUDED, INVALID_JSON_BODY, LEASE, NO_BODY, PREFIX, TEXT_BODY, WRONG_LEASE, Route, corpus, _wire_input,
)
from tests.devices.test_ack_module_matrix import ACK_MATRIX, DELIVERY_SWITCH, prepare_ack
from tests.module_helpers import disable_module
from tests.parity_0120.adapter_api.adapter_case import CHILDREN, enable
from tests.return_helpers import make_space, make_user
from tests.test_machine_service_workflow import machine

pytestmark = [pytest.mark.django_db, pytest.mark.area_devices]
NOT_FOUND = (404, "not_found", b'{"detail":"Not found.","code":"not_found"}')


def test_signed_registry_partitions_into_addressed_routes_and_explicit_exclusions():
    addressed = {(route.name, route.method) for route in ADDRESSED}
    signed = {(name.removeprefix(PREFIX), method) for (name, method), entry in DEVICE_ROUTES.items()
              if entry.auth_mode == DEVICE_SIGNATURE}
    assert len(signed) == 41
    assert len(addressed) == 32
    assert len({route.id for route in ADDRESSED}) == len(ADDRESSED)
    assert not addressed & EXCLUDED.keys()
    assert signed == addressed | EXCLUDED.keys()
    for name, method in EXCLUDED:
        assert not ROUTES[PREFIX + name, method][1], EXCLUDED[name, method]


@dataclass(frozen=True)
class Signer:
    device: Device
    private: bytes


def _signer(space, kind, *, generation=2):
    private, raw = generate_keypair()
    public = encode_key(raw)
    device = Device.objects.create(
        makerspace=space, name="Census device", kind=kind, status="active",
        key_version=generation, public_key=public, key_fingerprint=fingerprint_public_key(public),
    )
    return Signer(device, private)


def _space(slug):
    space = make_space(slug)
    space.enabled_modules = sorted(set(space.enabled_modules) | {"qr_print_batches"})
    enable(space, features=("machines.integrations", *CHILDREN, "machines.sessions",
                            "loans.enabled", "inventory.self_checkout"))
    return space


def _binding(device, route, *, hidden=False, retired=False):
    space = device.makerspace
    general = ["status", "events", "access.authorize", "session.start", "session.stop", "usage.log",
               "job.dispatch", "file.fetch", "media.stream", "media.snapshot", "artifact.upload",
               "access.cache", "diagnostics"]
    if route.family in {"label", "label-command", "kiosk"} or route.name == "adapter-kiosk-start":
        capability = "checkout.kiosk" if "kiosk" in route.name else "label.print"
        return AdapterBinding.objects.create(makerspace=space, device=device, target_type="space",
                                             capabilities=[capability], enabled=not hidden)
    return AdapterBinding.objects.create(makerspace=space, device=device, target_type="machine",
                                         machine=machine(space, is_active=not retired), capabilities=general,
                                         enabled=not hidden)


def _job(device, route, *, hidden=False, retired=False, stale=False, queued=False):
    space = device.makerspace
    if device.kind == Device.Kind.ADAPTER:
        bound = _binding(device, route, hidden=hidden, retired=retired)
        target_machine = bound.machine
    elif hidden:
        # This request exists on a different machine than the one the printer serves.
        target_machine = machine(space)
    else:
        binding = PrinterDeviceBinding.objects.filter(device=device).first()
        if binding is not None:
            target_machine = binding.machine
        else:
            target_machine = machine(space)
            PrinterDeviceBinding.objects.create(makerspace=space, device=device, machine=target_machine)
            if route.name == "integration-job-report":
                MachineTypeIntegration.objects.create(
                    makerspace=space, machine_type=target_machine.machine_type, kind="printer_agent", enabled=True)
    queue, _ = ServiceQueue.objects.get_or_create(
        makerspace=space, machine_type=target_machine.machine_type, name=f"Census queue {target_machine.pk}",
    )
    request = MachineServiceRequest.objects.create(
        makerspace=space, queue=queue, assigned_machine=target_machine, status="in_progress",
        title="Census run", requester=device.census_member, started_at=timezone.now(),
    )
    status = "leased" if route.name.endswith("-ack") else "acknowledged"
    command = DeviceCommand.objects.create(
        makerspace=space, device=device, device_key_version=device.key_version - int(stale),
        kind="adapter_job" if device.kind == Device.Kind.ADAPTER else "printer_job",
        status="queued" if queued else status,
        lease_token_digest=None if queued else protocol.sha256_hex(LEASE.encode()),
        lease_expires_at=None if queued else timezone.now() + timedelta(minutes=20),
    )
    run = "run_1" if route.name == "integration-job-report" and not (hidden or stale) else f"run-{uuid4().hex}"
    if route.name == "adapter-job-ack":
        run = f"pending-{run}"
    job = PrinterJob.objects.create(
        command=command, makerspace=space, device=device, machine=target_machine, service_request=request,
        machine_id_snapshot=target_machine.pk, machine_name=target_machine.name, service_request_id_snapshot=request.pk,
        service_request_name=request.title, external_job_id=run,
    )
    if route.name == "integration-job-report":
        return request.pk
    return command.pk if route.name == "command-ack" else job.pk


def _label(device, route, *, hidden=False, archived=False, stale=False, pending=False):
    space = device.makerspace
    binding = _binding(device, route, hidden=hidden) if device.kind == Device.Kind.ADAPTER else None
    batch = QrPrintBatch.objects.create(makerspace=space, title="Census labels", status="archived" if archived else "printed")
    awaiting_ack = route.name == "command-ack"
    command = DeviceCommand.objects.create(
        makerspace=space, device=device, device_key_version=device.key_version - int(stale),
        kind="label_print", status="leased" if awaiting_ack else "acknowledged",
        lease_token_digest=protocol.sha256_hex(LEASE.encode()),
        lease_expires_at=timezone.now() + timedelta(minutes=20) if awaiting_ack else None,
    )
    label = LabelPrintCommand.objects.create(
        makerspace=space, device=device, command=command, batch=batch, request_id=uuid4(),
        batch_id_snapshot=batch.pk, batch_title_snapshot=batch.title, item_count_snapshot=1,
        result="succeeded" if archived and not pending else "pending",
        completed_at=timezone.now() if archived and not pending else None,
    )
    if binding is not None:
        notification = AdapterCommand.objects.create(
            makerspace=space, device=device, binding=binding, device_key_version=device.key_version,
            capability="label.print", command="print", params={"label_command_id": str(label.pk)},
            expires_at=timezone.now() + timedelta(minutes=20),
        )
        record(None, "devices.adapter_label_queued", makerspace=space, target=device,
               meta={"command_id": str(notification.pk), "label_command_id": str(label.pk)})
    return command.pk if route.family == "label-command" else label.pk


def _adapter_target(device, route, *, hidden=False, retired=False, stale=False, terminal=False):
    space = device.makerspace
    now = timezone.now()
    expires = now + timedelta(minutes=20)
    if route.family == "config":
        version = AdapterConfigVersion.objects.create(
            makerspace=space, device=device, version=device.census_config_version,
            acked_at=now if stale else None, ack_outcome="applied" if stale else "",
        )
        if stale:
            record(None, "devices.adapter_config_acked", makerspace=space, target=device,
                   meta={"version": version.version, "key_version": device.key_version - 1})
        return version.version
    binding = _binding(device, route, hidden=hidden, retired=retired)
    if route.family == "binding":
        return binding.pk
    if route.family == "kiosk":
        sid = uuid4().hex
        cache.set(KEY.format(sid), {
            "makerspace_id": space.pk, "device_id": str(device.pk), "key_version": device.key_version,
            "binding_id": str(binding.pk), "user_id": device.census_member.pk,
            "binding_generation": binding_generation(binding, device.key_version - int(stale)),
        }, timeout=1200)
        return sid
    if route.family == "session":
        return MachineSession.objects.create(
            makerspace=space, machine=binding.machine, machine_type=binding.machine.machine_type,
            source="device", started_at=now - timedelta(minutes=1), member=device.census_member,
            device_job_ref=binding_generation(binding, device.key_version - int(stale)),
        ).pk
    if route.family == "adapter-command":
        digest = protocol.sha256_hex(LEASE.encode())
        command = AdapterCommand.objects.create(
            makerspace=space, device=device, binding=binding, capability="diagnostics", command="log_bundle",
            status="succeeded" if terminal else "leased", device_key_version=device.key_version - int(stale),
            lease_token_digest=None if terminal else digest, lease_expires_at=expires, expires_at=expires,
        )
        if terminal:
            record(None, "devices.adapter_command_acked", makerspace=space, target=device, meta={
                "command_id": str(command.pk), "binding_id": str(binding.pk), "outcome": "succeeded",
                "key_version": device.key_version, "lease_digest": digest, "intent_sha256": "unused",
            })
        return command.pk
    if route.family == "watch":
        watch = AdapterWatch.objects.create(
            makerspace=space, binding=binding, expires_at=expires, audio=True, record=True, audio_notice_ack=True)
        record(None, "devices.adapter_watch_started", makerspace=space, target=device, meta={
            "watch_id": str(watch.pk), "binding_id": str(binding.pk), "key_version": device.key_version - int(stale),
        })
        return watch.pk
    assert route.family == "artifact"
    artifact = AdapterArtifact.objects.create(
        makerspace=space, binding=binding, operation_id=uuid4(), status="ready", kind="log_bundle",
        content_type="application/gzip", size_bytes=123, object_key=f"census/{uuid4().hex}", expires_at=expires)
    record(None, "devices.adapter_artifact_requested", makerspace=space, target=device, meta={
        "artifact_id": str(artifact.pk), "binding_id": str(binding.pk), "key_version": device.key_version - int(stale),
    })
    return artifact.pk


def _make_target(device, route, **state):
    if route.family == "job":
        return _job(device, route, **state)
    if route.family in {"label", "label-command"}:
        return _label(device, route, **state)
    return _adapter_target(device, route, **state)


@contextmanager
def _off(space, feature):
    field = "enabled_features" if "." in feature else "enabled_modules"
    values = getattr(space, field)
    assert feature in values
    setattr(space, field, [value for value in values if value != feature])
    space.save(update_fields=[field])
    try:
        yield
    finally:
        setattr(space, field, values)
        space.save(update_fields=[field])


def _send(client, signer, route, ident, payload):
    payload, query = _wire_input(route, ident, payload)
    converters = ROUTES[route.operation][1]
    if route.selector == "path":
        assert len(converters) == 1
        url = target(route.operation, **{next(iter(converters)): ident})
    else:
        url = target(route.operation)
    if query:
        url += "?" + urlencode(query)
    content_type = "text/plain" if payload is TEXT_BODY else "application/json"
    body = payload if payload is TEXT_BODY or payload is INVALID_JSON_BODY else (
        b"" if payload is NO_BODY else json.dumps(payload, separators=(",", ":")).encode("ascii"))
    proof = signed_headers(signer.device.pk, signer.device.key_version, signer.private, target=url,
                           method=route.method, body=body)
    response = client.generic(route.method, url, body, content_type=content_type, **proof)
    data = response.data
    code = data.get("code") if isinstance(data, dict) else None
    if code is None and response.status_code == 400:
        code = _field_codes(data)
    return response.status_code, code, response.content


def _field_codes(detail):
    if isinstance(detail, dict):
        return set().union(*map(_field_codes, detail.values()))
    if isinstance(detail, list):
        return set().union(*map(_field_codes, detail))
    return {getattr(detail, "code", None)}


def _unknown_status(binding_id, now):
    body = {"results": [{"binding_id": str(binding_id), "result": "unknown_binding"}],
            "config_version": 0, "server_time": int(now.timestamp())}
    return 200, None, json.dumps(body, separators=(",", ":")).encode("ascii")


def _delivery_gates(route):
    if route.family == "adapter-command":
        return (DIAGNOSTICS_SWITCH,)
    if route.name != "command-ack":
        return ()
    if route.credential == Device.Kind.ADAPTER:
        return ("qr_print_batches", "machines.integrations")
    return ("machine_service" if route.family == "job" else "qr_print_batches",)


@pytest.mark.parametrize("route", ADDRESSED, ids=lambda route: route.id)
def test_inaccessible_signed_targets_are_wire_identical_to_unknown(route, monkeypatch):
    # Keep real signature and nonce checks. A matrix this dense would hit the per-device rate window.
    monkeypatch.setattr(FixedWindowRateThrottle, "allow_request", lambda *_: True)
    space, other = _space("oracle-home"), _space("oracle-foreign")
    home = _signer(space, route.credential)
    sibling = _signer(space, route.credential)
    foreign = _signer(other, route.credential)
    if route.family in {"job", "kiosk", "session"}:
        home.device.census_member = sibling.device.census_member = make_user("oracle-member")
        foreign.device.census_member = make_user("oracle-foreign-member")
    if route.family == "config":
        for version, signer in enumerate((home, sibling, foreign), start=1):
            signer.device.census_config_version = version

    live = _make_target(home.device, route)
    inaccessible = {"other-tenant": _make_target(foreign.device, route),
                    "other-device": _make_target(sibling.device, route)}
    if route.family not in {"config", "label", "label-command"}:
        kind = "other-binding" if route.family == "job" and route.credential == Device.Kind.PRINTER else "disabled-binding"
        inaccessible[kind] = _make_target(home.device, route, hidden=True)
    if route.family in {"label", "label-command"}:
        inaccessible["archived-batch"] = _make_target(home.device, route, archived=True)
        if route.name == "label-command-result":
            inaccessible["archived-pending"] = _make_target(home.device, route, archived=True, pending=True)
        if route.credential == Device.Kind.ADAPTER:
            inaccessible["disabled-binding"] = _make_target(home.device, route, hidden=True)
    if route.family in {"artifact", "watch", "session", "adapter-command"} or (
        route.family == "binding" and route.name != "adapter-kiosk-start"
    ) or (route.family == "job" and route.credential == Device.Kind.ADAPTER):
        inaccessible["retired-machine"] = _make_target(home.device, route, retired=True)
    if route.family != "binding":
        if route.family == "config":
            home.device.census_config_version = 10
        inaccessible["wrong-session" if route.family in {"session", "kiosk"} else "previous-generation"] = (
            _make_target(home.device, route, stale=True))
    converters = ROUTES[route.operation][1]
    unknown = 2**30 if any(converter.regex == "[0-9]+" for converter in converters.values()) else uuid4()
    if route.family == "config":
        unknown = 999_999_999  # Must be a valid wire config version.
    elif route.family == "kiosk":
        unknown = uuid4().hex
    assert unknown not in {*inaccessible.values(), live}
    client = APIClient()
    probes = list(corpus(route, storage_probes=True))
    assert len(probes) >= 50
    now = timezone.now()
    if route.name == "adapter-status":
        # Freeze the response clock without modifying signature or nonce timestamps.
        monkeypatch.setattr(services_adapter_status, "timezone", SimpleNamespace(now=lambda: now))
    for index, payload in probes:
        missing = _send(client, home, route, unknown, payload)
        for kind, ident in inaccessible.items():
            if kind == "archived-pending":
                continue  # the caller's own open label: gone, not unknown (its own test below)
            # The status contract echoes the caller's binding ID in each result.
            expected = _unknown_status(ident, now) if route.name == "adapter-status" and missing[0] == 200 else missing
            assert _send(client, home, route, ident, payload) == expected, (route.id, kind, index)

    for gate in _delivery_gates(route):
        with _off(space, gate):
            for index, payload in probes:
                missing = _send(client, home, route, unknown, payload)
                for kind, ident in inaccessible.items():
                    assert _send(client, home, route, ident, payload) == missing, (route.id, gate, kind, index)
    if route.family in {"watch", "artifact"}:
        switch = AUDIO_SWITCH if route.family == "watch" else DIAGNOSTICS_SWITCH
        with _off(space, switch):
            for index, payload in probes:
                missing = _send(client, home, route, unknown, payload)
                assert _send(client, home, route, live, payload) == missing, (route.id, "stored-child", index)

    switch = (
        "machines.integrations" if route.name.startswith(("adapter-", "integration-")) else
        "qr_print_batches" if route.family == "label" else "devices"
    )
    route_gates = (switch, "machine_service") if route.name == "adapter-job-ack" else (switch,)
    for gate in route_gates:
        with _off(space, gate):
            for index, payload in probes:
                missing = _send(client, home, route, unknown, payload)
                for kind, ident in inaccessible.items():
                    assert _send(client, home, route, ident, payload) == missing, (route.id, gate, kind, index)

    if route.family == "job" and route.credential == Device.Kind.PRINTER:
        bound_machine = PrinterDeviceBinding.objects.get(device=home.device).machine
        type(bound_machine).objects.filter(pk=bound_machine.pk).update(is_active=False)
        for index, payload in probes:
            missing = _send(client, home, route, unknown, payload)
            assert _send(client, home, route, live, payload) == missing, (route.id, "retired-machine", index)


# HEAD contract for addressed ACKs. Use the protected matrix's fixtures and
# expectations so its command stages and gate combinations stay in sync.
@pytest.mark.parametrize(("kind", "stage", "gate", "expected"), [
    pytest.param(kind, stage, gate, disabled if gate else enabled, id=f"{kind}-{stage}-{gate or 'enabled'}")
    for kind, stage, enabled, disabled in ACK_MATRIX
    for gate in (None, DELIVERY_SWITCH[kind], *(("machines.integrations",) if kind == "adapter_job" else ()))
])
def test_head_ack_contract(kind, stage, gate, expected, monkeypatch):
    monkeypatch.setattr(FixedWindowRateThrottle, "allow_request", lambda *_: True)
    space, target, acknowledge, first = prepare_ack(kind, stage)
    if gate:
        disable_module(space, gate)
    audits = AuditLog.objects.filter(makerspace=space)
    old_ids = set(audits.values_list("pk", flat=True))
    before = DeviceCommand.objects.values().get(pk=target.command_id)

    status, code, action = expected
    reply = acknowledge()
    assert (reply.status_code, reply.data.get("code")) == (status, code), reply.content
    assert list(audits.exclude(pk__in=old_ids).values_list("action", flat=True)) == ([action] if action else [])
    target.refresh_from_db()
    if status == 404:
        assert reply.content == acknowledge(pk=uuid4()).content == NOT_FOUND[2]
    if action == "devices.command_acknowledged":
        assert target.command.status == reply.data["status"] == "acknowledged"
    elif action:
        assert (target.command.status, target.command.last_error_code, target.command.lease_token_digest,
                target.command.lease_expires_at) == ("cancelled", "target_unavailable", None, None)
        if kind in {"label_print", "adapter_label"}:
            assert (target.result, target.result_code) == ("failed", "target_unavailable")
        else:
            assert target.state == "cancelled"
    else:
        assert DeviceCommand.objects.values().get(pk=target.command_id) == before
        if status == 200:
            assert reply.content == first.content


@pytest.mark.parametrize("route", [route for route in ADDRESSED if route.name in {"command-ack", "adapter-command-ack"}],
                         ids=lambda route: route.id)
def test_head_addressed_ack_lease_and_payload_checks(route, monkeypatch):
    monkeypatch.setattr(FixedWindowRateThrottle, "allow_request", lambda *_: True)
    space = _space("oracle-owner")
    signer = _signer(space, route.credential)
    if route.family == "job":
        signer.device.census_member = make_user("oracle-owner-member")
    client = APIClient()
    adapter_command = route.family == "adapter-command"
    probes = dict(corpus(route))
    wrong = {**probes["correct-lease"], "lease_token": WRONG_LEASE}

    live = _make_target(signer.device, route)
    if not adapter_command:
        assert _send(client, signer, route, live, wrong)[:2] == (409, "printer_conflict")
    else:
        receipt = _make_target(signer.device, route, terminal=True)
        for ident in (live, receipt):
            assert _send(client, signer, route, ident, wrong)[:2] == (409, "lease_mismatch")

    for gate in _delivery_gates(route):
        live = _make_target(signer.device, route)
        with _off(space, gate):
            assert _send(client, signer, route, live, wrong)[:2] == (
                409, "lease_mismatch" if adapter_command else "printer_conflict")
            if not adapter_command:
                reply = _send(client, signer, route, live, probes["missing-lease"])
                assert reply[:2] == (400, {"required"}), reply
            reply = _send(client, signer, route, live, probes["correct-lease-extra"])
            assert reply[:2] == (400, "invalid_payload" if adapter_command else {"invalid"}), reply
            reply = _send(client, signer, route, live, probes["correct-lease"])
            if gate == "machines.integrations" and route.credential == Device.Kind.ADAPTER:
                # The adapter's own switch is off: the route is unavailable and nothing moves.
                assert reply[:2] == (404, "not_found"), reply
                assert DeviceCommand.objects.get(pk=live).status == "leased"
                continue
            assert reply[:2] == ((200, None) if adapter_command else (409, "printer_conflict")), reply
            if adapter_command:
                row = AdapterCommand.objects.get(pk=live)
                action = "devices.adapter_command_acked"
                assert (row.status, row.result_code, row.lease_token_digest) == (
                    probes["correct-lease"]["outcome"], probes["correct-lease"]["result_code"], None)
            else:
                row = DeviceCommand.objects.get(pk=live)
                action = "devices.printer_job_cancelled" if route.family == "job" else "devices.label_command_failed"
                assert (row.status, row.last_error_code, row.lease_token_digest, row.lease_expires_at) == (
                    "cancelled", "target_unavailable", None, None)
            assert AuditLog.objects.filter(makerspace=space, action=action, meta__command_id=str(live)).count() == 1


def test_head_adapter_dispatch_owner_gets_reserved_vendor_id_validation(monkeypatch):
    monkeypatch.setattr(FixedWindowRateThrottle, "allow_request", lambda *_: True)
    space = _space("oracle-owner")
    signer = _signer(space, Device.Kind.ADAPTER)
    signer.device.census_member = make_user("oracle-owner-member")
    route = Route("adapter-job-ack", "job")
    ident = _make_target(signer.device, route)
    body = {"lease_token": LEASE, "external_job_id": "pending-probe"}
    client = APIClient()
    assert _send(client, signer, route, ident, body)[:2] == (400, "external_job_id_reserved")
    assert _send(client, signer, route, ident, {
        "lease_token": WRONG_LEASE, "external_job_id": "vendor-1932",
    }) == (409, "printer_conflict", b'{"detail":"Lease token does not own this command.","code":"printer_conflict"}')
    job = PrinterJob.objects.get(pk=ident)
    assert job.command.status == "leased" and job.external_job_id.startswith("pending-")


def test_head_adapter_dispatch_owner_gets_conflict_before_a_lease_exists():
    space, other = _space("oracle-owner"), _space("oracle-foreign")
    signer, foreign = (_signer(tenant, Device.Kind.ADAPTER) for tenant in (space, other))
    signer.device.census_member = make_user("oracle-owner-member")
    route = Route("adapter-job-ack", "job")
    ident = _make_target(signer.device, route, queued=True)
    job = PrinterJob.objects.select_related("command").get(pk=ident)
    old_audits = set(AuditLog.objects.filter(makerspace=space).values_list("pk", flat=True))
    body = {"lease_token": "x" * 40, "external_job_id": "ext-1"}
    client = APIClient()

    assert _send(client, signer, route, ident, body) == (
        409, "printer_conflict", b'{"detail":"Lease token does not own this command.","code":"printer_conflict"}',
    )
    assert _send(client, foreign, route, ident, body) == _send(client, foreign, route, uuid4(), body) == NOT_FOUND
    retained = PrinterJob.objects.select_related("command").get(pk=ident)
    assert (retained.command.status, retained.command.lease_token_digest, retained.command.lease_expires_at) == (
        "queued", None, None,
    )
    assert (retained.external_job_id, retained.state) == (job.external_job_id, job.state)
    assert set(AuditLog.objects.filter(makerspace=space).values_list("pk", flat=True)) == old_audits


@pytest.mark.parametrize("kind", [Device.Kind.LABEL_PRINTER, Device.Kind.ADAPTER])
def test_archived_pending_label_result_is_gone_once_and_only_for_its_own_device(kind):
    space = _space("oracle-label-archive")
    signer, sibling = _signer(space, kind), _signer(space, kind)
    foreign = _signer(_space("oracle-label-archive-other"), kind)
    route = Route("label-command-result", "label", credential=kind)
    archived = _label(signer.device, route, archived=True, pending=True)
    if kind == Device.Kind.ADAPTER:
        _binding(sibling.device, route)
        _binding(foreign.device, route)
    labels = LabelPrintCommand.objects.filter(pk=archived)
    commands = DeviceCommand.objects.filter(pk=labels.get().command_id)
    audits = AuditLog.objects.filter(makerspace=space)
    before = (labels.values().get(), commands.values().get(), audits.count())
    payload = {"operation_id": str(uuid4()), "outcome": "succeeded", "result_code": "ok"}
    client = APIClient()

    assert _send(client, signer, route, uuid4(), payload) == NOT_FOUND
    for other in (sibling, foreign):
        assert _send(client, other, route, archived, payload) == NOT_FOUND
    malformed = {**payload, "outcome": "unheard-of"}
    assert _send(client, signer, route, archived, malformed) == _send(client, signer, route, uuid4(), malformed)
    assert (labels.values().get(), commands.values().get(), audits.count()) == before

    # Released label printers read 410 and stop: the open command is cancelled and no result is kept.
    assert _send(client, signer, route, archived, payload)[:2] == (410, "label_gone")
    assert (labels.get().result, commands.get().status) == ("failed", DeviceCommand.Status.CANCELLED)
    assert not LabelPrintResult.objects.filter(label_command_id=archived).exists()
    assert _send(client, signer, route, archived, payload) == NOT_FOUND


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_label_caller_without_print_binding_is_denied_before_lookup(method):
    space = _space("oracle-label-denied")
    signer = _signer(space, Device.Kind.ADAPTER)
    route = Route("label-command-content" if method == "GET" else "label-command-result", "label", method)
    archived = _label(signer.device, route, hidden=True)
    body = NO_BODY if method == "GET" else {"operation_id": str(uuid4()), "outcome": "succeeded", "result_code": "ok"}
    expected = (403, "permission_denied",
                b'{"detail":"Device authorization is no longer active.","code":"permission_denied"}')
    client = APIClient()
    assert _send(client, signer, route, uuid4(), body) == expected
    assert _send(client, signer, route, archived, body) == expected


def test_unknown_status_with_diagnostics_disabled_still_updates_liveness(monkeypatch):
    space = _space("oracle-diagnostics-off")
    signer = _signer(space, Device.Kind.ADAPTER)
    route = Route("adapter-status", "binding", selector="binding_id", batch="items")
    unknown, now = uuid4(), timezone.now()
    monkeypatch.setattr(services_adapter_status, "timezone", SimpleNamespace(now=lambda: now))
    with _off(space, DIAGNOSTICS_SWITCH):
        assert _send(APIClient(), signer, route, unknown, {
            "observed_at": int(now.timestamp()), "state": "idle", "diagnostics": {"health": "ok"},
        }) == _unknown_status(unknown, now)
    signer.device.refresh_from_db()
    assert signer.device.last_seen_at == now


def test_recording_mime_and_dispatch_vendor_validation_precede_closed_gates():
    space = _space("oracle-before-gates")
    signer = _signer(space, Device.Kind.ADAPTER)
    client = APIClient()
    with _off(space, "machines.integrations.recording"):
        assert _send(client, signer, Route("adapter-media-recording", "watch"), uuid4(), {
            "content_type": "image/jpeg", "size_bytes": 123,
        })[:2] == (400, "content_type_not_allowed")
    with _off(space, "machines.integrations"):
        assert _send(client, signer, Route("adapter-job-ack", "job"), uuid4(), {
            "lease_token": LEASE, "external_job_id": "pending-probe",
        })[:2] == (400, "external_job_id_reserved")


def test_job_files_ignore_plaintext_and_kiosk_scan_checks_unknown_session_first():
    space = _space("oracle-body-and-session")
    signer = _signer(space, Device.Kind.ADAPTER)
    client = APIClient()
    for body in (TEXT_BODY, INVALID_JSON_BODY):
        assert _send(client, signer, Route("adapter-job-file", "job", method="GET"), uuid4(), body) == NOT_FOUND
    with _off(space, "inventory.self_checkout"):
        assert _send(client, signer, Route("adapter-kiosk-scan", "kiosk"), uuid4().hex, {
            "qr_payload": "unknown",
        }) == NOT_FOUND

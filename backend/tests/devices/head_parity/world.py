"""Factories for the signed replay matrix, using the shared device schema."""

from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import urlencode
from uuid import UUID, uuid4
import json

from django.core.cache import cache
from django.utils import timezone
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from apps.audit.services import record
from apps.boxes.models import QrCode
from apps.devices import protocol
from apps.devices.models import (
    AdapterArtifact, AdapterBinding, AdapterCommand, AdapterConfigVersion, AdapterCredential, AdapterWatch,
    Device, DeviceCommand, LabelPrintCommand, MachineTypeIntegration, PrinterDeviceBinding, PrinterJob,
)
from apps.devices.services_adapter_core import credential_digest
from apps.devices.services_adapter_kiosk import KEY
from apps.devices.services_adapter_sessions import REF
from apps.ed25519 import encode_key, fingerprint_public_key
from apps.machines.models import MachineServiceRequest, MachineSession, ServiceQueue
from apps.operations.models import QrPrintBatch, QrPrintBatchItem
from tests.devices.census_support_cx9_wp2r3b import ROUTES, target
from tests.devices.helpers import signed_headers
from tests.devices.head_parity.cases import INVALID_JSON_BODY, LEASE, NFC, NO_BODY, TEXT_BODY, Route, _wire_input
from tests.parity_0120.adapter_api.adapter_case import CHILDREN, enable
from tests.return_helpers import make_issue_evidence, make_product, make_return_evidence, make_space
from tests.test_machine_service_workflow import machine
from tests.test_public_self_checkout import eligible_member

LEASE_DIGEST = protocol.sha256_hex(LEASE.encode())
KIOSK_PROOF = "kiosk-proof"
WRONG_KIOSK_PROOF = "wrong-kiosk-proof"
CAPABILITIES = [
    "status", "events", "access.authorize", "session.start", "session.stop", "usage.log", "job.dispatch",
    "file.fetch", "media.stream", "media.snapshot", "artifact.upload", "access.cache", "diagnostics",
]


@dataclass(frozen=True)
class Signer:
    device: Device
    private: bytes


def _signer(space, kind):
    key = Ed25519PrivateKey.from_private_bytes(uuid4().bytes + uuid4().bytes)
    private = key.private_bytes_raw()
    public = encode_key(key.public_key().public_bytes_raw())
    return Signer(Device.objects.create(
        makerspace=space, name="Parity device", kind=kind, status="active", key_version=1,
        public_key=public, key_fingerprint=fingerprint_public_key(public),
        last_seen_at=timezone.now() - timedelta(hours=1),
    ), private)


def send(client, signer, route, ident, payload, *, nonce=None):
    payload, query = _wire_input(route, ident, payload)
    selectors = ROUTES[route.operation][1]
    url = target(route.operation, **({next(iter(selectors)): ident} if selectors else {}))
    if query:
        url += "?" + urlencode(query)
    media_type = "text/plain" if payload is TEXT_BODY else "application/json"
    if payload is not TEXT_BODY and payload is not INVALID_JSON_BODY:
        payload = b"" if payload is NO_BODY else json.dumps(payload, separators=(",", ":")).encode("ascii")
    proof = signed_headers(signer.device.pk, signer.device.key_version, signer.private, target=url,
                           method=route.method, body=payload, nonce=nonce)
    return client.generic(route.method, url, payload, content_type=media_type, **proof)


def space_for(slug):
    space = make_space(slug)
    # Membership checks are a separate axis. The member still has an active community membership.
    space.enabled_modules = sorted((set(space.enabled_modules) | {"qr_print_batches", "member_accounts"}) - {"membership"})
    enable(space, features=("machines.integrations", *CHILDREN, "machines.sessions",
                            "loans.enabled", "inventory.self_checkout"))
    return space


def switch_off(space, gate):
    if gate != "on":
        field = "enabled_features" if "." in gate else "enabled_modules"
        enabled = getattr(space, field)
        assert gate in enabled, gate
        setattr(space, field, [key for key in enabled if key != gate])
        space.save(update_fields=[field])


def _binding(device, *, disabled=False, retired=False, capability=None):
    space = device.makerspace
    if capability in {"checkout.kiosk", "label.print"}:
        return AdapterBinding.objects.create(makerspace=space, device=device, target_type="space",
                                             capabilities=[capability], enabled=not disabled)
    return AdapterBinding.objects.create(makerspace=space, device=device, target_type="machine",
                                         machine=machine(space, is_active=not retired), capabilities=CAPABILITIES,
                                         enabled=not disabled)


def _printer(device, *, retired=False):
    space = device.makerspace
    target_machine = machine(space, is_active=not retired)
    PrinterDeviceBinding.objects.create(makerspace=space, device=device, machine=target_machine)
    MachineTypeIntegration.objects.create(makerspace=space, machine_type=target_machine.machine_type,
                                          kind="printer_agent", enabled=True)
    return target_machine


def _job(device, route, member, kind, *, queue=False):
    space = device.makerspace
    if device.kind == Device.Kind.ADAPTER:
        binding = _binding(device, disabled=kind == "disabled-binding", retired=kind == "retired-machine")
        target_machine = binding.machine
    else:
        target_machine = _printer(device, retired=kind == "retired-machine")
        if kind == "other-binding":
            target_machine = machine(space)
    service_queue = ServiceQueue.objects.create(
        makerspace=space, machine_type=target_machine.machine_type, name="Parity queue",
    )
    request = MachineServiceRequest.objects.create(
        makerspace=space, queue=service_queue, assigned_machine=target_machine, status="in_progress",
        title="Parity run", requester=member, started_at=timezone.now(),
    )
    if route.name == "integration-queue":
        return request.pk
    leased = route.name.endswith("-ack")
    command = DeviceCommand.objects.create(
        makerspace=space, device=device, device_key_version=device.key_version - (kind == "previous-generation"),
        kind="adapter_job" if device.kind == Device.Kind.ADAPTER else "printer_job",
        status="queued" if queue else "leased" if leased else "acknowledged",
        lease_token_digest=None if queue else LEASE_DIGEST,
        lease_expires_at=timezone.now() + timedelta(minutes=20) if leased else None,
    )
    job = PrinterJob.objects.create(
        command=command, makerspace=space, device=device, machine=target_machine, service_request=request,
        machine_id_snapshot=target_machine.pk, machine_name=target_machine.name,
        service_request_id_snapshot=request.pk, service_request_name=request.title,
        external_job_id="pending-parity" if route.name == "adapter-job-ack" or queue else "run_1",
    )
    if route.name == "integration-job-report":
        return request.pk
    return command.pk if route.name == "command-ack" else job.pk


def _label(device, route, kind, *, queue=False):
    space = device.makerspace
    binding = None
    if device.kind == Device.Kind.ADAPTER:
        binding = _binding(device, disabled=kind in {"disabled-binding", "no-label-binding"},
                           capability="label.print")
        if kind == "disabled-binding":
            _binding(device, capability="label.print")
    terminal = kind == "archived-batch"
    batch = QrPrintBatch.objects.create(makerspace=space, title="Parity labels",
                                       status="archived" if kind.startswith("archived-") else "printed")
    code = QrCode.objects.create(makerspace=space, target_type=QrCode.TargetType.PRODUCT, target_id=1)
    QrPrintBatchItem.objects.create(batch=batch, qr_code=code, label_text="Parity label",
                                    target_type=code.target_type, target_id=code.target_id)
    leased = route.name == "command-ack"
    command = DeviceCommand.objects.create(
        makerspace=space, device=device, device_key_version=device.key_version - (kind == "previous-generation"),
        kind="label_print", status="queued" if queue else "leased" if leased else "acknowledged",
        lease_token_digest=None if queue else LEASE_DIGEST,
        lease_expires_at=timezone.now() + timedelta(minutes=20) if leased else None,
    )
    label = LabelPrintCommand.objects.create(
        makerspace=space, device=device, command=command, batch=batch, request_id=uuid4(),
        batch_id_snapshot=batch.pk, batch_title_snapshot=batch.title, item_count_snapshot=1,
        result="succeeded" if terminal else "pending", completed_at=timezone.now() if terminal else None,
    )
    if binding is not None:
        notice = AdapterCommand.objects.create(
            makerspace=space, device=device, binding=binding, device_key_version=device.key_version,
            capability="label.print", command="print", params={"label_command_id": str(label.pk)},
            expires_at=timezone.now() + timedelta(minutes=20),
        )
        record(None, "devices.adapter_label_queued", makerspace=space, target=device,
               meta={"command_id": str(notice.pk), "label_command_id": str(label.pk)})
    return command.pk if route.family == "label-command" else label.pk


def member_for(space, route):
    member = eligible_member(space, username=f"{space.slug}-member")
    # This endpoint reads stored digests and signs them verbatim. Give it a
    # stable fixture digest so the complete signed response stays comparable.
    if route.name == "adapter-access-cache":
        digest = protocol.sha256_hex(f"head-parity-nfc/{space.slug}".encode("ascii"))
    else:
        digest = credential_digest(space.pk, "nfc", NFC)
    AdapterCredential.objects.create(makerspace=space, user=member, kind="nfc", digest=digest)
    return member


def _adapter(device, route, member, kind, client, signer):
    space = device.makerspace
    now = timezone.now()
    expires = now + timedelta(minutes=20)
    previous = kind == "previous-generation"
    key_version = device.key_version - previous
    if route.family == "config":
        version = {"other-tenant": 11, "other-device": 12}.get(kind, 13)
        AdapterConfigVersion.objects.create(makerspace=space, device=device, version=version,
                                            acked_at=now if previous else None, ack_outcome="applied" if previous else "")
        if previous:
            record(None, "devices.adapter_config_acked", makerspace=space, target=device,
                   meta={"version": version, "key_version": key_version})
        return version
    kiosk = route.family == "kiosk" or route.name == "adapter-kiosk-start"
    binding = _binding(device, disabled=kind == "disabled-binding" and route.family != "kiosk",
                       retired=kind == "retired-machine", capability="checkout.kiosk" if kiosk else None)
    if route.family == "binding":
        return binding.pk
    if route.family == "kiosk":
        start = Route("adapter-kiosk-start", "binding", selector="binding_id")
        response = send(client, signer, start, binding.pk, {"credential": {"type": "nfc", "value": NFC}})
        if response.exc_info is not None:
            raise response.exc_info[1]
        assert response.status_code == 201, response.content
        assert response.data.get("allowed") is True, response.content
        sid = response.data["session_id"]
        if previous:
            data = cache.get(KEY.format(sid))
            cache.set(KEY.format(sid), {**data, "key_version": key_version}, timeout=1200)
        if kind == "disabled-binding":
            AdapterBinding.objects.filter(pk=binding.pk).update(enabled=False)
        return sid
    if route.family == "session":
        # This is the legacy form emitted by HEAD. The current stop service also admits it
        # while a matching binding exists and the session predates no key rotation.
        return MachineSession.objects.create(
            makerspace=space, machine=binding.machine, machine_type=binding.machine.machine_type,
            source="device", started_at=now - timedelta(minutes=1), member=member,
            device_job_ref=REF.format(device.pk if not previous else UUID(int=1)),
        ).pk
    if route.family == "adapter-command":
        return AdapterCommand.objects.create(
            makerspace=space, device=device, binding=binding, capability="diagnostics", command="log_bundle",
            status="queued" if route.name.endswith("-lease") else "leased", device_key_version=key_version,
            lease_token_digest=None if route.name.endswith("-lease") else LEASE_DIGEST,
            lease_expires_at=None if route.name.endswith("-lease") else expires, expires_at=expires,
        ).pk
    if route.family == "watch":
        watch = AdapterWatch.objects.create(
            makerspace=space, binding=binding, expires_at=expires, audio=True, record=True, audio_notice_ack=True)
        record(None, "devices.adapter_watch_started", makerspace=space, target=device, meta={
            "watch_id": str(watch.pk), "binding_id": str(binding.pk), "key_version": key_version,
        })
        return watch.pk
    assert route.family == "artifact"
    artifact = AdapterArtifact.objects.create(
        makerspace=space, binding=binding, operation_id=uuid4(), status="ready", kind="log_bundle",
        content_type="application/gzip", size_bytes=123, object_key=f"parity/{uuid4().hex}", expires_at=expires)
    record(None, "devices.adapter_artifact_requested", makerspace=space, target=device, meta={
        "artifact_id": str(artifact.pk), "binding_id": str(binding.pk), "key_version": key_version,
    })
    return artifact.pk


def seed(route, kind, home, other, member, other_member, client):
    """Build one scenario before its gates are applied. The caller is always home."""
    route_name = route.name
    device = home.device
    addressed = other if kind == "other-tenant" else _signer(device.makerspace, device.kind) if kind == "other-device" else home
    addressed_member = other_member if kind == "other-tenant" else member
    if route.family == "self":
        if kind == "empty" or route_name in {"heartbeat", "adapter-time", "adapter-hello"}:
            if route_name == "integration-queue":
                _printer(device)
        elif route_name in {"integration-queue", "adapter-job-lease"} or (
            route_name == "command-lease" and device.kind == Device.Kind.PRINTER
        ):
            _job(device, route, member, kind, queue=True)
        elif route_name == "command-lease" and device.kind in {Device.Kind.ADAPTER, Device.Kind.LABEL_PRINTER}:
            _label(device, route, kind, queue=True)
        elif route_name == "adapter-bindings":
            _binding(device)
        elif route_name in {"adapter-command-lease", "adapter-config"}:
            family = "adapter-command" if route_name == "adapter-command-lease" else "config"
            _adapter(device, Route(route_name, family), member, kind, client, home)
        return None, {}
    if route_name == "integration-job-report" and kind in {"unknown", "other-device", "other-tenant"}:
        _printer(device)
    if route.family == "label" and device.kind == Device.Kind.ADAPTER and kind in {
        "unknown", "other-tenant", "other-device",
    }:
        _binding(device, capability="label.print")
    if kind == "unknown":
        selectors = ROUTES[route.operation][1]
        if route.family == "config" or any(c.regex == "[0-9]+" for c in selectors.values()):
            return 999_999_999, {}
        if route.family == "kiosk":
            sid = UUID(int=255).hex
            return sid, _kiosk_payloads(route, sid, client, home, member, prepare_loan=False)
        return UUID(int=255), {}
    if route.family == "job":
        return _job(addressed.device, route, addressed_member, kind), {}
    if route.family in {"label", "label-command"}:
        ident = _label(addressed.device, route, kind)
        if kind == "no-label-binding":
            return UUID(int=255), {}
        return ident, {}
    ident = _adapter(addressed.device, route, addressed_member, kind, client, addressed)
    return ident, _kiosk_payloads(route, ident, client, addressed, addressed_member, prepare_loan=kind == "addressed")


def kiosk_probes(route):
    if route.name in {"adapter-kiosk-issue", "adapter-kiosk-return"}:
        return KIOSK_PROOF, WRONG_KIOSK_PROOF
    return ()


def _kiosk_payloads(route, sid, client, signer, member, *, prepare_loan):
    if not kiosk_probes(route):
        return {}
    from apps.boxes.qr_lookup import label_value

    space = signer.device.makerspace
    product = make_product(space, public_self_checkout_enabled=True)
    qr = QrCode.objects.create(makerspace=space, target_type=QrCode.TargetType.PRODUCT, target_id=product.pk)
    qr_payload = label_value(qr)
    returning = route.name == "adapter-kiosk-return"
    if returning and prepare_loan:
        issued = make_issue_evidence(space, member)
        issue = Route("adapter-kiosk-issue", "kiosk")
        response = send(client, signer, issue, sid, {"qr_payload": qr_payload, "evidence_id": issued.pk})
        if response.exc_info is not None:
            raise response.exc_info[1]
        assert response.status_code == 201, response.content
    evidence = (make_return_evidence if returning else make_issue_evidence)(space, member)
    proof = {"qr_payload": qr_payload, "evidence_id": evidence.pk}
    if returning:
        proof["remark"] = "Returned"
    return {KIOSK_PROOF: proof, WRONG_KIOSK_PROOF: {**proof, "evidence_id": 999_999_999}}

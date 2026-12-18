"""Signed HTTP case shapes shared by the current census and the HEAD recorder."""

from dataclasses import dataclass
from itertools import islice
from uuid import UUID

from apps.devices.models import Device
from apps.devices.route_registry import DEVICE_ROUTES, DEVICE_SIGNATURE
from tests.devices._head_validators import adapter as head
from tests.devices.test_diagnostics_differential import DRF, QUERIES, batch_sample, example, payloads

PREFIX = "devices:device-"
LEASE = "l" * 43
WRONG_LEASE = "w" * 43
NFC = "04A1B2C3D4"
EPOCH = 1782748800
MIN_PAYLOADS = 52
NO_BODY = object()
BATCH_EXTRA = object()
TEXT_BODY = b"ignored ASCII body"
INVALID_JSON_BODY = b'{"ignored":'

EXCLUDED = {
    ("heartbeat", "POST"): "Reports for the signing device itself.",
    ("command-lease", "POST"): "Leases the next command from the credential's queue.",
    ("integration-queue", "GET"): "Lists work for the signing printer's current integration.",
    ("adapter-hello", "POST"): "Declares the signing adapter's profile.",
    ("adapter-bindings", "GET"): "Lists the signing adapter's bindings.",
    ("adapter-command-lease", "POST"): "Leases the next adapter command from its queue.",
    ("adapter-job-lease", "POST"): "Leases the next dispatch from the adapter's queue.",
    ("adapter-config", "GET"): "Fetches the signing adapter's latest configuration.",
    ("adapter-time", "GET"): "Signs the server time and echoes a caller-chosen nonce.",
}


@dataclass(frozen=True)
class Route:
    name: str
    family: str
    method: str = "POST"
    selector: str = "path"
    credential: str = Device.Kind.ADAPTER
    batch: str = ""

    @property
    def operation(self):
        return PREFIX + self.name, self.method

    @property
    def id(self):
        return f"{self.name}-{self.method}-{self.credential}"


ADDRESSED = (
    *(Route("command-ack", "job" if kind == "printer" else "label-command", credential=kind)
      for kind in ("printer", "label_printer", "adapter")),
    *(Route(name, "job", credential=Device.Kind.PRINTER)
      for name in ("printer-job-telemetry", "printer-job-result", "integration-job-report")),
    *(Route(name, "label", method, credential=kind)
      for name, method in (("label-command-content", "GET"), ("label-command-result", "POST"))
      for kind in (Device.Kind.LABEL_PRINTER, Device.Kind.ADAPTER)),
    *(Route(name, "binding", selector="binding_id", batch=batch) for name, batch in (
        ("adapter-status", "items"), ("adapter-events", "events"), ("adapter-access", ""),
        ("adapter-session-start", ""), ("adapter-usage", ""), ("adapter-kiosk-start", ""),
        ("adapter-artifact-request", ""), ("adapter-offline-decisions", "decisions"),
    )),
    Route("adapter-access-cache", "binding", "GET", "query"),
    Route("adapter-command-ack", "adapter-command"),
    Route("adapter-session-stop", "session"),
    *(Route(f"adapter-job-{verb}", "job", method)
      for verb, method in (("ack", "POST"), ("progress", "POST"), ("report", "POST"), ("file", "GET"))),
    *(Route(f"adapter-kiosk-{verb}", "kiosk", method)
      for verb, method in (("end", "DELETE"), ("scan", "POST"), ("evidence", "POST"),
                           ("issue", "POST"), ("return", "POST"))),
    *(Route(f"adapter-media-{verb}", "watch", method)
      for verb, method in (("signal", "GET"), ("signal", "POST"), ("snapshot", "POST"), ("recording", "POST"))),
    Route("adapter-artifact-complete", "artifact"),
    Route("adapter-config-ack", "config", selector="version"),
)



# Gate names are part of the manifest, so both checkouts exercise the same cells.
FEATURES = "machines.integrations"
GATE_FEATURES = {
    "adapter-access": ("access",),
    "adapter-access-cache": ("access", "offline_cache"),
    "adapter-offline-decisions": ("access", "offline_cache"),
    "adapter-usage": ("usage_billing",),
    "adapter-session-start": ("access",),
    "adapter-status": ("diagnostics",),
    "adapter-command-ack": ("diagnostics",),
    "adapter-command-lease": ("diagnostics",),
    "adapter-artifact-request": ("artifacts", "diagnostics"),
    "adapter-artifact-complete": ("artifacts", "diagnostics"),
}


def routes():
    signed = {key: entry for key, entry in DEVICE_ROUTES.items() if entry.auth_mode == DEVICE_SIGNATURE}
    assert len(signed) == 41
    result = ADDRESSED + tuple(
        Route(name, "self", method, selector="none", credential=kind)
        for name, method in EXCLUDED
        for kind in sorted(signed[PREFIX + name, method].kinds)
    )
    assert {route.operation for route in result} == set(signed)
    return result


def gates(route):
    switches = set(DEVICE_ROUTES[route.operation].modules)
    if route.name.startswith(("adapter-", "integration-")) or route.credential == Device.Kind.ADAPTER:
        switches.add(FEATURES)
        switches.update(f"{FEATURES}.{name}" for name in GATE_FEATURES.get(route.name, ()))
    if route.name.startswith("adapter-kiosk-"):
        switches.update((f"{FEATURES}.kiosk", "inventory.self_checkout"))
    if route.name.startswith("adapter-media-"):
        switches.update((f"{FEATURES}.video", f"{FEATURES}.audio"))
    if route.name == "adapter-media-recording":
        switches.add(f"{FEATURES}.recording")
    if route.name.startswith("adapter-session-"):
        switches.add("machines.sessions")
    if route.name in {"command-ack", "command-lease", "adapter-job-ack"}:
        if route.credential in (Device.Kind.ADAPTER, Device.Kind.LABEL_PRINTER):
            switches.add("qr_print_batches")
        if route.credential in (Device.Kind.ADAPTER, Device.Kind.PRINTER):
            switches.add("machine_service")
    return ("on", *sorted(switches))


def target_kinds(route):
    if route.family == "self":
        return ("empty", "addressed") if route.name in {
            "command-lease", "integration-queue", "adapter-bindings", "adapter-command-lease",
            "adapter-job-lease", "adapter-config",
        } else ("addressed",)
    kinds = ["unknown", "other-tenant", "other-device", "addressed"]
    if route.family != "config" and (route.credential == Device.Kind.ADAPTER or route.family == "job"):
        kinds.append("disabled-binding" if route.credential == Device.Kind.ADAPTER else "other-binding")
    if route.family == "job" or route.family in {"watch", "artifact", "session", "adapter-command"} or (
        route.family == "binding" and route.name != "adapter-kiosk-start"
    ):
        kinds.append("retired-machine")
    if route.family in {"label", "label-command"}:
        kinds.append("archived-batch")
        if route.family == "label":
            kinds.append("archived-pending")
        if route.credential == Device.Kind.ADAPTER:
            kinds.append("no-label-binding")
    if route.family != "binding":
        kinds.append("previous-generation")
    return tuple(kinds)


@dataclass(frozen=True)
class Case:
    route: Route
    gate: str
    target: str
    probe: str | int
    payload: object

    @property
    def id(self):
        return f"{self.route.id}/{self.gate}/{self.target}/{self.probe}"


def cases(route, gate, target_kind):
    for probe, payload in corpus(route):
        yield Case(route, gate, target_kind, probe, payload)
    if target_kind == "addressed":
        yield Case(route, gate, target_kind, "wrong-signature", next(iter(corpus(route)))[1])


def corpus(route, *, storage_probes=False):
    if route.batch:
        sample = batch_sample(route.name.removeprefix("adapter-"))[route.batch][0]
    elif route.name in DRF:
        sample = DRF[route.name][2]
    elif route.method == "POST" and route.name.removeprefix("adapter-") in head.SCHEMAS:
        sample = example(head.SCHEMAS[route.name.removeprefix("adapter-")])
    else:
        sample = {}
    sample = dict(sample)
    # The sender pins the selector so mutating it cannot turn a comparison into two misses.
    sample.pop(route.selector, None)
    if route.name.endswith("-ack") and "lease_token" in sample:
        sample["lease_token"] = WRONG_LEASE
    if route.name == "adapter-job-ack":
        sample["external_job_id"] = "vendor-1932"
    if route.name == "adapter-artifact-request":
        sample = {"kind": "thumbnail", "content_type": "image/jpeg",
                  "operation_id": str(UUID(int=3)), "size_bytes": 123}
    if route.name == "adapter-media-signal" and route.method == "GET":
        field, value, _validator = QUERIES["media-signal"]
        sample = {"query": {field: value}}
    if route.name == "adapter-hello":
        sample = {"protocol_version": 1, "adapter_kind": "fdm_printer",
                  "capabilities": [{"name": "status", "version": 1}]}
    if route.name == "adapter-time":
        sample = {"query": {"nonce": QUERIES["time"][1]}}
    if route.name == "adapter-status":
        yield "diagnostics", {**sample, "diagnostics": {"health": "ok"}}
    if route.name == "adapter-media-recording":
        yield "unsupported-recording-mime", {"content_type": "image/jpeg", "size_bytes": 123}
        yield "valid-recording", {"content_type": "video/webm", "size_bytes": 123}
    if route.name == "adapter-job-file":
        yield "plaintext-body", TEXT_BODY
        yield "unstructured-json-body", INVALID_JSON_BODY
    if route.name == "adapter-artifact-request":
        yield "diagnostic-artifact", {"kind": "log_bundle", "content_type": "application/gzip",
                                     "operation_id": sample["operation_id"], "size_bytes": 123}
    if route.name in {"adapter-kiosk-start", "adapter-access", "adapter-session-start"}:
        yield "valid-credential", {"credential": {"type": "nfc", "value": NFC}}
        yield "wrong-credential", {"credential": {"type": "nfc", "value": "04FFFFFFFF"}}
    if route.family == "kiosk":
        if route.name == "adapter-kiosk-scan":
            yield "scan", {"qr_payload": "unknown-parity-tool"}
        if route.name == "adapter-kiosk-evidence":
            yield "valid-evidence", {"evidence_type": "issue", "content_type": "image/png"}
    if route.name == "adapter-media-snapshot":
        yield "valid-frame", {"content_type": "image/jpeg", "data": "/9j/2Q=="}
    if route.name == "adapter-offline-decisions":
        yield "recent-decision", {**sample, "allowed": False, "decided_at": EPOCH}
    if route.name in {"adapter-job-report", "printer-job-result"}:
        yield "result-without-consumables", {key: value for key, value in sample.items()
                                             if key != "consumptions"}
    if route.name == "adapter-job-report":
        yield "valid-job-result", {"operation_id": str(UUID(int=3)), "outcome": "completed", "actual_minutes": 1}
    # Add clean lease controls before mutating the unproven seed.
    yield "extra", {**sample, "extra": True}
    if "lease_token" in sample:
        yield "wrong-lease", sample
        yield "missing-lease", {key: value for key, value in sample.items() if key != "lease_token"}
        yield "correct-lease", {**sample, "lease_token": LEASE}
        yield "correct-lease-extra", {**sample, "lease_token": LEASE, "extra": True}
    if route.name == "adapter-events":
        yield "adapter-note", sample
        yield "maintenance-fault", {**sample, "type": "maintenance.fault", "observed_at": EPOCH,
                                    "data": {"code": "hotend_clog", "severity": "info"}}
    if route.batch:
        yield "extra-envelope", BATCH_EXTRA
    if route.name == "adapter-job-ack":
        yield "reserved-vendor", {**sample, "external_job_id": "pending-probe"}
    if route.name == "adapter-artifact-request":
        yield "unsupported-artifact-mime", {**sample, "content_type": "image/gif"}
        yield "oversize-artifact", {**sample, "size_bytes": 5 * 2**20 + 1}
    if route.name == "adapter-media-signal" and route.method == "POST":
        yield "viewer-only-signal", {"kind": "ptt_on"}
    if route.name == "integration-job-report":
        yield "start", {"event": "started", "external_job_id": "run_1"}
        yield "malformed-start", {"event": "started", "external_job_id": []}
    if route.method in {"GET", "DELETE"} or route.family == "artifact":
        yield "empty-wire-body", NO_BODY
    if storage_probes:
        yield "nul", {**sample, "probe": "bad\x00"}
        yield "surrogate", {**sample, "probe": "\ud800"}
    yield from enumerate(islice(payloads(1932, sample), MIN_PAYLOADS))



def _wire_input(route, ident, payload):
    query = {}
    extra_envelope = payload is BATCH_EXTRA
    if extra_envelope:
        payload = {}
    if route.selector == "query":
        query["binding_id"] = str(ident)
    elif route.selector not in ("path", "none"):
        payload = payload if isinstance(payload, dict) else {"probe": payload}
        payload = {**payload, route.selector: ident if route.selector == "version" else str(ident)}
    if route.batch:
        payload = {route.batch: [payload]}
        if extra_envelope:
            payload["extra"] = True
    if route.method == "GET" and isinstance(payload, dict) and isinstance(payload.get("query"), dict):
        query.update({key: str(value) for key, value in payload["query"].items()})
    return payload, query



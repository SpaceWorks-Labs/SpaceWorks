"""One decision-order row per signed device route and HTTP method."""
from typing import NamedTuple


class SignedRouteOrder(NamedTuple):
    features: tuple[str, ...]
    live_target: str
    receipt_scope: str
    intent: str


DEVICES = ("devices",)
PRINT = (*DEVICES, "machines", "machine_service")
LABEL = (*DEVICES, "qr_print_batches")
INTEGRATED = (*PRINT, "machines.integrations")
ACCESS = "machines.integrations.access"
VIDEO = "machines.integrations.video"
KIOSK = (*INTEGRATED, "machines.integrations.kiosk", "inventory.self_checkout")
ARTIFACT = (*INTEGRATED, "machines.integrations.artifacts")
ARTIFACT_KIND = "requested/stored kind: machines.integrations.diagnostics or machines.integrations.audio_recording"
OFFLINE = (*INTEGRATED, "machines.integrations.offline_cache")
COMMAND_KIND = "stored capability: machines.integrations.access, machines.integrations.video, or machines.integrations.diagnostics"
EVENT_KIND = ("requested/stored capability: machines.integrations.access, machines.integrations.video, "
              "machines.integrations.audio, machines.integrations.talk, or machines.integrations.detections")
GENERIC_COMMAND_KIND = ("per command: machines and machine_service for jobs, or qr_print_batches for labels "
                        "with machines.integrations for adapter targets")
WATCH_TRACKS = "stored watch tracks: machines.integrations.audio or machines.integrations.talk when used"
AUDIO_RECORDING = "machines.integrations.audio_recording when the stored watch records audio"
KIOSK_RECEIPT = "session, device, borrower, and single-use evidence_id; conflict on changed intent"
OPTIONAL_BODY = "no business body; class S checks all supplied text after feature gating"
WATCH = "live watch opened by the current credential generation"
CAMERA = "live binding serving media.stream or media.snapshot"


SIGNED_ROUTE_ORDER = {
    ("heartbeat", "POST"): SignedRouteOrder(DEVICES + ("machines.integrations for snapshot",),
        "current device; active integration for optional snapshot", "freshness and display per current binding",
        "status snapshot and observed_at"),
    ("command-lease", "POST"): SignedRouteOrder((*DEVICES, GENERIC_COMMAND_KIND),
        "current device and deliverable job or label batch", "queue lease; cancel and audit undeliverable commands", "empty body"),
    ("command-ack", "POST"): SignedRouteOrder((*DEVICES, GENERIC_COMMAND_KIND),
        "current command generation and active job or live label batch",
        "command and lease digest; require proof before closed delivery gate handling", "lease_token"),
    ("printer-job-telemetry", "POST"): SignedRouteOrder(PRINT, "current job, live machine and printer binding",
        "none", "external_job_id, telemetry_state, progress_percent"),
    ("printer-job-result", "POST"): SignedRouteOrder(PRINT, "current job, live machine and printer binding",
        "device generation, binding, job, run and operation", "result and consumptions"),
    ("label-command-content", "GET"): SignedRouteOrder(LABEL + ("machines.integrations for adapter",),
        "current command and queued label.print binding; conceal archived batch before terminal state",
        "none", f"label_id; {OPTIONAL_BODY}"),
    ("label-command-result", "POST"): SignedRouteOrder(LABEL + ("machines.integrations for adapter",),
        "current command and queued label.print binding; unavailable batch yields 410 for eligible first result",
        "command and operation", "outcome, result_code"),
    ("integration-queue", "GET"): SignedRouteOrder(INTEGRATED, "current printer, active integration and machine",
        "none", OPTIONAL_BODY),
    ("integration-job-report", "POST"): SignedRouteOrder(INTEGRATED, "active printer integration, request and run",
        "device generation, binding, run and operation", "event, external_job_id, result and consumptions"),
    ("adapter-hello", "POST"): SignedRouteOrder(INTEGRATED, "current adapter", "none", "declaration and health"),
    ("adapter-bindings", "GET"): SignedRouteOrder(INTEGRATED, "current adapter and enabled live targets", "none", OPTIONAL_BODY),
    ("adapter-status", "POST"): SignedRouteOrder((*INTEGRATED, "machines.integrations.diagnostics for diagnostics"),
        "envelope first; enabled binding and active machine for each stored item",
        "none; a valid batch refreshes liveness even if every binding is unknown", "observed_at, state and status fields"),
    ("adapter-events", "POST"): SignedRouteOrder((*INTEGRATED, EVENT_KIND),
        "envelope first; live binding of event capability where addressed",
        "device generation, original binding, capability, operation; legacy null binding requires binding history",
        "type, observed_at, data"),
    ("adapter-command-lease", "POST"): SignedRouteOrder((*INTEGRATED, COMMAND_KIND),
        "current adapter and live queued command binding/generation",
        "queue lease; command expiry and terminal delivery failure are audited atomically", OPTIONAL_BODY),
    ("adapter-command-ack", "POST"): SignedRouteOrder((*INTEGRATED, COMMAND_KIND),
        "current command generation and live binding",
        "require lease proof before closed capability handling; audit expiry or delivery failure",
        "lease_token, outcome, result_code"),
    ("adapter-access", "POST"): SignedRouteOrder((*INTEGRATED, ACCESS), "live access.authorize binding",
        "none", "credential"),
    ("adapter-session-start", "POST"): SignedRouteOrder((*INTEGRATED, ACCESS, "machines.sessions"),
        "active machine and session.start binding", "none", "credential, event_id"),
    ("adapter-session-stop", "POST"): SignedRouteOrder((*INTEGRATED, "machines.sessions"),
        "active machine, originating session and live session.stop binding", "session, binding and generation",
        "reason and usage minutes"),
    ("adapter-usage", "POST"): SignedRouteOrder((*INTEGRATED, "machines.integrations.usage_billing"),
        "active machine and usage.log binding", "device generation, binding, operation", "usage interval and outcome"),
    ("adapter-job-lease", "POST"): SignedRouteOrder(INTEGRATED, "live job.dispatch binding and current queued job",
        "queue lease", OPTIONAL_BODY),
    ("adapter-job-ack", "POST"): SignedRouteOrder(INTEGRATED, "current job and live job.dispatch binding",
        "job, command generation and lease", "lease_token, external_job_id"),
    ("adapter-job-progress", "POST"): SignedRouteOrder(INTEGRATED, "current job and live job.dispatch binding",
        "none", "progress_percent"),
    ("adapter-job-report", "POST"): SignedRouteOrder(INTEGRATED, "current job and live job.dispatch binding",
        "device generation, binding, run and operation", "result, consumptions, profile consumptions"),
    ("adapter-job-file", "GET"): SignedRouteOrder(INTEGRATED, "current acknowledged job and live job.dispatch binding",
        "none", f"job_id; {OPTIONAL_BODY}"),
    ("adapter-kiosk-start", "POST"): SignedRouteOrder(KIOSK, "live checkout.kiosk binding", "none", "credential"),
    ("adapter-kiosk-end", "DELETE"): SignedRouteOrder(KIOSK, "live cached session and checkout.kiosk binding",
        "none", f"sid; {OPTIONAL_BODY}"),
    ("adapter-kiosk-scan", "POST"): SignedRouteOrder(KIOSK, "live cached session and checkout.kiosk binding",
        "none", "qr_payload"),
    ("adapter-kiosk-evidence", "POST"): SignedRouteOrder(KIOSK, "live cached session and checkout.kiosk binding",
        "none", "evidence_type, content_type, size_bytes"),
    ("adapter-kiosk-issue", "POST"): SignedRouteOrder(KIOSK, "live kiosk session, binding and checkout eligibility",
        f"{KIOSK_RECEIPT}; replay 201", "qr_payload and evidence_id"),
    ("adapter-kiosk-return", "POST"): SignedRouteOrder(KIOSK, "live cached session and checkout.kiosk binding",
        f"{KIOSK_RECEIPT}; replay 200", "qr_payload, evidence_id and remark; fresh trim validation before photo promotion"),
    ("adapter-media-signal", "GET"): SignedRouteOrder((*INTEGRATED, VIDEO, WATCH_TRACKS),
        f"{WATCH} and {CAMERA}", "none", f"after; {OPTIONAL_BODY}"),
    ("adapter-media-signal", "POST"): SignedRouteOrder((*INTEGRATED, VIDEO, WATCH_TRACKS),
        f"{WATCH} and {CAMERA}", "none", "kind, sdp, candidate"),
    ("adapter-media-snapshot", "POST"): SignedRouteOrder((*INTEGRATED, VIDEO, WATCH_TRACKS),
        f"{WATCH} and {CAMERA}", "none", "content_type, data"),
    ("adapter-media-recording", "POST"): SignedRouteOrder((*INTEGRATED, VIDEO, "machines.integrations.recording", WATCH_TRACKS, AUDIO_RECORDING),
        f"{WATCH}, recording opt-in and {CAMERA}", "one recording per watch", "content_type, size_bytes"),
    ("adapter-artifact-request", "POST"): SignedRouteOrder((*ARTIFACT, ARTIFACT_KIND),
        "live artifact.upload binding", "binding, credential generation and operation",
        "kind, MIME, bytes, links and submitted capture time when retained; receipt misses check quota and storage"),
    ("adapter-artifact-complete", "POST"): SignedRouteOrder((*ARTIFACT, ARTIFACT_KIND),
        "owned artifact and live artifact.upload binding", "artifact id, binding and generation",
        f"artifact_id; {OPTIONAL_BODY}"),
    ("adapter-access-cache", "GET"): SignedRouteOrder(OFFLINE, "live access.cache binding", "none", f"binding_id; {OPTIONAL_BODY}"),
    ("adapter-offline-decisions", "POST"): SignedRouteOrder(OFFLINE, "each live access.cache binding",
        "device generation, binding and operation", "credential digest, decision, reason, decided_at"),
    ("adapter-config", "GET"): SignedRouteOrder(INTEGRATED, "current adapter", "none", OPTIONAL_BODY),
    ("adapter-config-ack", "POST"): SignedRouteOrder(INTEGRATED, "current adapter and assigned config version",
        "device generation and config version", "outcome and detail; changed intent returns operation_conflict"),
    ("adapter-time", "GET"): SignedRouteOrder(INTEGRATED, "current adapter", "none", f"nonce; {OPTIONAL_BODY}"),
}


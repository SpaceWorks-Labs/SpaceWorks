"""Allowed HEAD disclosures, crash fixes, closed-module differences and audit additions.

References are relative to backend/apps/devices at 4b226822e. The comparator
also requires the current response and effects to agree with the unknown case.
"""

from dataclasses import dataclass


# Exact validation response bytes for a non-object JSON request body.
HEAD_CRASH_BODIES = frozenset({b'{"non_field_errors":["An object is required."]}'})

# Decision 1975. The recorder projects both command audits and kiosk replay
# receipts as AuditLog action rows. Each applies only to the caller's target:
# the device's queued command or the admitted member's handover.
AUDIT_ADDED_ALLOWLIST = {
    "audit.AuditLog": {
        ("adapter-command-lease-POST-adapter", "machines.integrations.diagnostics"):
            "devices.adapter_command_delivery_failed",
        ("adapter-kiosk-issue-POST-adapter", "on"): "devices.adapter_kiosk_handover",
        ("adapter-kiosk-return-POST-adapter", "on"): "devices.adapter_kiosk_handover",
    },
}


@dataclass(frozen=True)
class ExceptionCase:
    patterns: tuple[str, ...]
    head_statuses: frozenset[int]
    reason: str
    evidence: str


@dataclass(frozen=True)
class ModuleOffCase:
    patterns: tuple[str, ...]
    head_statuses: frozenset[int]
    response: tuple[int, bytes]
    evidence: str


_NOT_FOUND = (404, b'{"detail":"Not found.","code":"not_found"}')

MODULE_OFF_ALLOWLIST = (
    ModuleOffCase(
        ("adapter-session-start-POST-adapter/machines.sessions/*/*",
         "adapter-session-stop-POST-adapter/machines.sessions/*/*"),
        frozenset({200}), _NOT_FOUND,
        "services_adapter_sessions.py:30-57,83-109; docs/INVARIANTS.md:4580-4584 "
        "requires device session reports to refuse while machines.sessions is off",
    ),
    ModuleOffCase(
        ("label-command-content-GET-adapter/machines.integrations/*/*",
         "label-command-result-POST-adapter/machines.integrations/*/*"),
        frozenset({200, 403}), _NOT_FOUND,
        "label_access.py:43-51, views_labels.py:72-89; docs/INVARIANTS.md:5324-5331,5355-5356 "
        "requires current adapter capability authority",
    ),
    ModuleOffCase(
        ("command-lease-POST-adapter/machine_service/*/*",
         "command-lease-POST-adapter/machines.integrations/*/*"),
        frozenset({200}), (200, b'{"command":null}'),
        "label_access.py:68-81, services_commands.py:85-140; docs/INVARIANTS.md:5324-5331,5355-5356 "
        "requires current adapter capability authority",
    ),
    ModuleOffCase(
        ("command-ack-POST-adapter/machine_service/*/correct-lease",
         "command-ack-POST-adapter/machines.integrations/*/correct-lease"),
        frozenset({200}), _NOT_FOUND,
        "label_access.py:68-81, services_commands.py:147-182; docs/INVARIANTS.md:5324-5331,5355-5356 "
        "requires current adapter capability authority for a new acknowledgement",
    ),
)


R4_ALLOWLIST = (
    ExceptionCase(
        ("adapter-kiosk-end-DELETE-adapter/inventory.self_checkout/disabled-binding/*",
         "adapter-kiosk-*-POST-adapter/inventory.self_checkout/disabled-binding/*"),
        frozenset({404}),
        "HEAD used a disabled binding's cached kiosk session to reach the self-checkout feature refusal.",
        "services_adapter_kiosk.py:113-126",
    ),
    ExceptionCase(
        ("adapter-status-POST-adapter/machines.integrations.diagnostics/addressed/diagnostics",),
        frozenset({200}),
        "HEAD stored a diagnostics item through a binding even though its diagnostics capability was off.",
        "services_adapter_status.py:49-91; docs/INVARIANTS.md:5320,5330-5332",
    ),
    ExceptionCase(
        ("command-ack-POST-*/*/previous-generation/*",
         "command-ack-POST-*/*/disabled-binding/*", "command-ack-POST-*/*/other-binding/*",
         "command-ack-POST-*/*/retired-machine/*", "command-ack-POST-*/*/archived-batch/*",
         "adapter-job-ack-POST-*/*/previous-generation/*", "adapter-job-ack-POST-*/*/disabled-binding/*",
         "adapter-job-ack-POST-*/*/retired-machine/*"),
        frozenset({200, 403, 409, 410}),
        "HEAD checked the addressed command or lease before checking current delivery authority.",
        "services_commands.py:147–165, services_adapter_jobs.py:99–105, printer_access.py:53–58",
    ),
    ExceptionCase(
        ("adapter-command-ack-POST-*/*/previous-generation/*",
         "adapter-command-ack-POST-*/*/disabled-binding/*",
         "adapter-command-ack-POST-*/*/retired-machine/*"),
        frozenset({200, 409, 410}),
        "HEAD scoped the command to the device but could disclose a retired key or unavailable binding.",
        "services_adapter_commands.py:146–154,170–203",
    ),
    ExceptionCase(
        ("label-command-result-POST-*/*/archived-pending/*", "label-command-result-POST-*/*/archived-batch/*",
         "label-command-content-GET-*/*/archived-pending/*", "label-command-content-GET-*/*/archived-batch/*",
         "label-command-*-*-*/*/previous-generation/*", "label-command-*-*-*/*/disabled-binding/*"),
        frozenset({200, 400, 403, 409, 410}),
        "HEAD exposed archived batch state, previous-key ownership, or delivery through an obsolete binding.",
        "label_access.py:54–66, services_label_delivery.py:43–53, services_label_results.py:29–47",
    ),
    ExceptionCase(
        ("printer-job-*-POST-*/*/previous-generation/*", "printer-job-*-POST-*/*/other-binding/*",
         "printer-job-*-POST-*/*/retired-machine/*", "adapter-job-*-*-*/*/previous-generation/*",
         "adapter-job-*-*-*/*/disabled-binding/*", "adapter-job-*-*-*/*/retired-machine/*",
         "integration-job-report-POST-*/*/other-device/*", "integration-job-report-POST-*/*/other-binding/*",
         "integration-job-report-POST-*/*/previous-generation/*",
         "integration-job-report-POST-*/*/retired-machine/*"),
        frozenset({200, 400, 403, 404, 409, 410}),
        "HEAD could report target-specific state or conflict after resolving a run outside current authority.",
        "printer_access.py:53–58,89–114, services_adapter_jobs.py:121–130,172–207, "
        "services_integration_reports.py:114–126,141–149",
    ),
    ExceptionCase(
        ("adapter-status-POST-*/*/retired-machine/*", "adapter-events-POST-*/*/retired-machine/*",
         "adapter-access-POST-*/*/retired-machine/*", "adapter-access-cache-GET-*/*/retired-machine/*",
         "adapter-session-start-POST-*/*/retired-machine/*", "adapter-usage-POST-*/*/retired-machine/*",
         "adapter-offline-decisions-POST-*/*/retired-machine/*", "adapter-artifact-request-POST-*/*/retired-machine/*"),
        frozenset({200, 201, 400, 409}),
        "HEAD resolved an enabled binding without requiring its machine to be live.",
        "adapter_access.py:81–89, services_adapter_status.py:58–65,105–123",
    ),
    ExceptionCase(
        ("adapter-session-stop-POST-*/*/disabled-binding/*", "adapter-session-stop-POST-*/*/retired-machine/*",
         "adapter-kiosk-*-*-*/*/disabled-binding/*", "adapter-media-*-*-*/*/disabled-binding/*",
         "adapter-media-*-*-*/*/previous-generation/*", "adapter-media-*-*-*/*/retired-machine/*",
         "adapter-media-*-*-*/machines.integrations.audio/addressed/*",
         "adapter-artifact-complete-POST-*/*/disabled-binding/*",
         "adapter-artifact-complete-POST-*/*/previous-generation/*",
         "adapter-artifact-complete-POST-*/*/retired-machine/*",
         "adapter-config-ack-POST-*/*/previous-generation/*"),
        frozenset({200, 201, 400, 403, 409, 410}),
        "HEAD could act on a stale session, watch, artifact or config after current binding or key authority was lost.",
        "services_adapter_sessions.py:89–101, services_adapter_kiosk.py:113–126, services_adapter_media.py:94–101, "
        "services_adapter_artifacts.py:130–165, services_adapter_config.py:69–80",
    ),
)

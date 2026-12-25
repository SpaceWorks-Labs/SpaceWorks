"""Small device stream merged into the existing email/chat template registry."""

from datetime import datetime, timezone

from .email_templates_registry_devices_defaults import DEFAULTS
from .email_templates_registry_helpers import EmailTemplateRegistryEntry, bag


# The member is told their session is ending; every other device notice is staff-only.
AUDIENCE = {"adapter_session_ending": "requester"}
# Detections reach staff AND the owner of the job running on the machine (decision 321c).
ALSO_REQUESTER = frozenset({"adapter_detection"})


def build_entries():
    fields = [
        {"name": f"device.{key}", "description": label}
        for key, label in (
            ("id", "Device identifier."), ("name", "Device name."),
            ("kind", "Device kind."), ("state", "Offline or recovered."),
            ("last_seen_at", "Last signed heartbeat time."),
            ("offline_since", "Offline threshold time."),
        )
    ] + [{"name": "now", "description": "State transition time."}]
    return {
        ("devices", audience, event): EmailTemplateRegistryEntry(
            label=f"Device {event}", description=f"Device notice: {event.replace('_', ' ')}.",
            fields=fields, default_subject=subject, default_text=text, default_html="",
            sample_context={"device": bag(id="00000000-0000-0000-0000-000000000001",
                                          name="Label printer", kind="label_printer",
                                          state=event, last_seen_at=datetime(2026, 10, 10, 10, 0, tzinfo=timezone.utc),
                                          offline_since=datetime(2026, 10, 10, 10, 5, tzinfo=timezone.utc)),
                            "now": datetime(2026, 10, 10, 10, 6, tzinfo=timezone.utc)},
        )
        for event, (subject, text) in DEFAULTS.items()
        for audience in sorted({AUDIENCE.get(event, "staff")} | ({"requester"} if event in ALSO_REQUESTER else set()))
    }

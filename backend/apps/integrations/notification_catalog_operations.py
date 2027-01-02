"""Decision 605(f): bounded, redacted operational attention vocabulary."""
from django.utils.translation import gettext_noop

EVENTS = ("delivery_attention_required", "fanout_dead", "evidence_cleanup_failed", "quota_warning")
PLATFORM_EVENTS = ("backup_failed", "space_backup_failed", "tenant_import_failed", "failure_escalated",
                   "event_offer_expiry_failed")
LABELS = {
    "delivery_attention_required": gettext_noop("Notification delivery needs attention"),
    "fanout_dead": gettext_noop("Notification fan-out stopped"),
    "evidence_cleanup_failed": gettext_noop("Evidence cleanup needs attention"),
    "quota_warning": gettext_noop("Notification quota warning"),
    "backup_failed": gettext_noop("Deployment backup failed"),
    "space_backup_failed": gettext_noop("Backup of one space failed"),
    "tenant_import_failed": gettext_noop("Tenant import failed"),
    "failure_escalated": gettext_noop("Integration failure has continued for 24 hours"),
    "event_offer_expiry_failed": gettext_noop("Event offers could not be closed"),
}
BODY = gettext_noop("An operation needs attention. Sign in to review its status and reconciliation options. No work has been resent automatically.")
DESCRIPTORS = tuple({"key": ("platform." if event in PLATFORM_EVENTS else "operations.") + event,
    "source_kind": "operations.attention", "event": event,
    "audience": "superadmin" if event in PLATFORM_EVENTS else "space_manager",
    "media": ("email",) if event in PLATFORM_EVENTS or event == "quota_warning" else ("email", "in_app"),
    "default_on": True, "rooms": False, "cooldown_seconds": 21600, "escalation_seconds": 86400,
    "unsupported_reason": "operational_attention_uses_independent_mail_and_inbox"}
    for event in EVENTS + PLATFORM_EVENTS)


def template_entries():
    from .email_templates_registry_helpers import EmailTemplateRegistryEntry, bag
    return {("accounts", "staff", event): EmailTemplateRegistryEntry(label=LABELS[event],
        description=gettext_noop("Operational summary without provider errors, object keys or personal data."),
        fields=[{"name": "makerspace.name", "description": gettext_noop("Makerspace name.")}]
            + ([{"name": key, "description": gettext_noop("Quota warning fact.")}
                for key in ("threshold", "quota_key", "period")] if event == "quota_warning" else []),
        default_subject=LABELS[event], default_text=(gettext_noop(
            # A percent sign, not a format code. xgettext:no-python-format
            "This space has used {{ threshold }}% of {{ quota_key }} for {{ period }}. Sign in to review usage and limits.")
            if event == "quota_warning" else BODY), default_html="",
        sample_context={"makerspace": bag(name="Demo workshop"), "threshold": 80, "quota_key": "sms", "period": "2026-11"}) for event in EVENTS}

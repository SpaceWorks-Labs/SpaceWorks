"""Private loan and booking outcomes reuse existing categories and editors."""
from django.utils.translation import gettext_noop

HARDWARE_EVENTS = ("return_due_changed", "problem_report_triaged", "kiosk_replay_unmet_rules")
BOOKING_EVENTS = ("arrival_reversed", "issue_resolved")
LABELS = {
    "return_due_changed": gettext_noop("Loan return deadline changed"),
    "problem_report_triaged": gettext_noop("Loan problem reviewed"),
    "kiosk_replay_unmet_rules": gettext_noop("Offline handover to check"),
    "arrival_reversed": gettext_noop("Booking arrival reversed"),
    "issue_resolved": gettext_noop("Booking issue resolved"),
}


def default_on(envelope, channel):
    """Triage and offline-handover staff inbox default on; an explicit tenant matrix OFF always wins."""
    if (envelope.source_kind, envelope.audience, channel) != ("hardware.outcome", "staff", "in_app") or (
            envelope.event not in ("problem_report_triaged", "kiosk_replay_unmet_rules")):
        return False
    from .models_notifications import NotificationPreference
    from apps.accounts import rbac
    return not rbac.scope_notification_policy(NotificationPreference.objects.all(), makerspace_id=envelope.makerspace_id).filter(
        feature=envelope.feature, channel=channel).exists()


def template_entries():
    from .email_templates_registry_helpers import EmailTemplateRegistryEntry, bag
    return {(stream, audience, event): EmailTemplateRegistryEntry(
        label=LABELS[event], description=gettext_noop("Private outcome; sign in to review the record."),
        fields=[{"name": key, "description": label} for key, label in (
            ("makerspace.name", gettext_noop("Makerspace name.")),
            ("old_due", gettext_noop("Previous deadline in the makerspace timezone.")),
            ("new_due", gettext_noop("Current deadline in the makerspace timezone.")),
            ("outcome", gettext_noop("Outcome code.")))],
        default_subject=LABELS[event],
        default_text=(gettext_noop("Your return deadline changed from {{ old_due }} to {{ new_due }}. Sign in to review your loan.")
                      if event == "return_due_changed" else
                      gettext_noop("A handover recorded offline did not meet an issue rule. Open the loan to check it.")
                      if event == "kiosk_replay_unmet_rules" else
                      gettext_noop("A record has been reviewed. Outcome: {{ outcome }}. Sign in to review it.")),
        default_html="", sample_context={"makerspace": bag(name="Demo workshop"),
            "old_due": "2026-11-16 10:00 UTC", "new_due": "2026-11-17 10:00 UTC", "outcome": event})
        for stream, events in (("hardware", HARDWARE_EVENTS), ("bookings", BOOKING_EVENTS))
        for event in events for audience in ("requester", "staff")}


def render(envelope):
    from .email_templates import render as render_template
    from .email_templates_registry_helpers import bag
    from .notification_links import local_link
    from apps.hardware_requests.notifications_p2 import content
    context = {"makerspace": bag(name=envelope.makerspace.name), **envelope.context}
    staff = envelope.audience == "staff" or (
        getattr(envelope, "source_kind", "") == "bookings.outcome" and envelope.audience == "member")
    rendered = render_template(envelope.makerspace, envelope.stream,
        "staff" if staff else "requester", envelope.event,
        context, recipient=envelope.recipient)
    tail = f"requests?id={envelope.context['request_id']}" if envelope.event == "kiosk_replay_unmet_rules" else ""
    return content(rendered, link=local_link(envelope.makerspace, "admin" if staff else "member", tail))

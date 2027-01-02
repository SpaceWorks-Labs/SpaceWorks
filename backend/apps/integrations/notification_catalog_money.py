"""Private reimbursement and core payout vocabulary (decisions 602/605).

Templates deliberately provide navigation only. No payee, receipt, bank account,
claim line or free-text reason is projected into another channel.
"""
from django.utils.translation import gettext_noop

REIMBURSEMENT_KINDS = (
    "requested", "awarded", "forfeited", "award_accepted", "award_reminder",
    "claim_open", "claim_reminder", "staff_claim_filed", "returned_for_info", "decision", "deadline_failed",
)
REVIEW_KINDS = ("queue", "claim_submitted", "claim_appealed")
PAYOUT_KINDS = (
    "approved", "decision_corrected", "cancelled", "payment_recorded", "payment_corrected",
    "payee_submitted", "payee_verified", "payee_correction", "held", "hold_released", "details_reminder",
)
REIMBURSEMENT_EVENTS = tuple("reimbursement." + key for key in REIMBURSEMENT_KINDS + REVIEW_KINDS)
PAYOUT_EVENTS = tuple("event_payout." + key for key in PAYOUT_KINDS + ("payee_review_required",))


LABELS = {
    "reimbursement.requested": gettext_noop("Reimbursement requested"),
    "reimbursement.awarded": gettext_noop("Reimbursement awarded"),
    "reimbursement.forfeited": gettext_noop("Reimbursement forfeited"),
    "reimbursement.award_accepted": gettext_noop("Award accepted"),
    "reimbursement.award_reminder": gettext_noop("Award reminder"),
    "reimbursement.claim_open": gettext_noop("Claim window opened"),
    "reimbursement.claim_reminder": gettext_noop("Claim reminder"),
    "reimbursement.staff_claim_filed": gettext_noop("Staff filed a claim"),
    "reimbursement.returned_for_info": gettext_noop("More claim information needed"),
    "reimbursement.decision": gettext_noop("Claim decision"),
    "reimbursement.deadline_failed": gettext_noop("A travel support step could not be completed"),
    "reimbursement.queue": gettext_noop("Reimbursement review queue"),
    "reimbursement.claim_submitted": gettext_noop("Claim submitted for review"),
    "reimbursement.claim_appealed": gettext_noop("Claim appeal awaiting review"),
    "event_payout.approved": gettext_noop("Payout approved"),
    "event_payout.decision_corrected": gettext_noop("Payout decision corrected"),
    "event_payout.cancelled": gettext_noop("Payout cancelled"),
    "event_payout.payment_recorded": gettext_noop("Payout payment recorded"),
    "event_payout.payment_corrected": gettext_noop("Payout payment corrected"),
    "event_payout.payee_submitted": gettext_noop("Payee details submitted"),
    "event_payout.payee_verified": gettext_noop("Payee details verified"),
    "event_payout.payee_correction": gettext_noop("Payee details need correction"),
    "event_payout.held": gettext_noop("Payout held"),
    "event_payout.hold_released": gettext_noop("Payout hold released"),
    "event_payout.details_reminder": gettext_noop("Payee details reminder"),
    "event_payout.payee_review_required": gettext_noop("Payee details awaiting review"),
}


def _programme_template_source(stream, key):
    from .notification_catalog_programme_updates import PROGRAMME_UPDATES, ROLE_EVENTS
    from .notification_catalog_sources import event_source
    if stream == "events" and key in PROGRAMME_UPDATES:
        if key in ROLE_EVENTS:
            return "events.volunteering|events.mentoring|events.hackathons"
        if key == "contribution_update":
            return "events.volunteering|events.mentoring"
        return event_source("events", key)
    return event_source("bookings", key) if stream == "bookings" and key == "arrival_reversed" else None


def require_template_source(space, stream, key):
    source = _programme_template_source(stream, key)
    if source:
        from apps.makerspaces.folded_capabilities import require_any_capability
        require_any_capability(space, source.split("|"))
    if stream == "events" and key.startswith("reimb_"):
        from apps.makerspaces.guards import require_module
        require_module(space, "events")
        require_module(space, "event_reimbursements")


def template_live(space, stream, key):
    source = _programme_template_source(stream, key)
    if source:
        from .notification_catalog_sources import source_live
        return source_live(space, source)
    if stream == "events" and key.startswith("reimb_"):
        from apps.makerspaces.platform import module_enabled
        return module_enabled(space, "events") and module_enabled(space, "event_reimbursements")
    return True


def settings_module(stream, key):
    from .notification_catalog_programme_updates import PROGRAMME_UPDATES
    from .notification_catalog_outcomes import BOOKING_EVENTS, HARDWARE_EVENTS
    if stream == "events" and key in PROGRAMME_UPDATES:
        return "events"
    if stream == "bookings" and key in BOOKING_EVENTS:
        return "bookings"
    if stream == "hardware" and key in HARDWARE_EVENTS:
        return "inventory"
    if stream == "accounts":
        return "notifications"
    if stream == "events" and key.startswith("reimb_"):
        return "events"
    if stream == "payments" and key.startswith("payout_"):
        return "payments"
    return None


def assert_template_write(actor, space, stream, key):
    module = settings_module(stream, key)
    if module:
        from apps.makerspaces.settings_authority import assert_setting_write
        assert_setting_write(actor, space, module, "notifications.template." + key)


def template_editable(actor, space, stream, key):
    module = settings_module(stream, key)
    if module:
        from apps.makerspaces.settings_authority import decide
        return decide(actor, space, module, "notifications.template." + key).allowed
    return True


def template_key(event):
    return event.replace("reimbursement.", "reimb_").replace("event_payout.", "payout_")


def template_entries():
    from .email_templates_registry_helpers import EmailTemplateRegistryEntry, bag
    entries = {}
    for stream, events in (("events", REIMBURSEMENT_EVENTS), ("payments", PAYOUT_EVENTS)):
        for event in events:
            staff = event in {"reimbursement." + key for key in REVIEW_KINDS} | {"event_payout.payee_review_required"}
            audience = "staff" if staff else "requester"
            entries[(stream, audience, template_key(event))] = EmailTemplateRegistryEntry(
                label=LABELS[event],
                description=gettext_noop("Private review navigation; contains no financial or payee details."),
                fields=[{"name": "makerspace.name", "description": gettext_noop("Makerspace name.")}],
                default_subject=gettext_noop("Reimbursement update"),
                default_text=(gettext_noop("Sign in to review the current reimbursement work queue.") if staff
                              else gettext_noop("Your reimbursement record has an update. Sign in to review it.")),
                default_html="", sample_context={"makerspace": bag(name="Demo workshop")})
    return entries


def render(envelope, link):
    from .email_templates import render as render_template
    from .email_templates_registry_helpers import bag
    message = render_template(envelope.makerspace, envelope.stream,
        "staff" if envelope.audience == "staff" else "requester", template_key(envelope.event),
        {"makerspace": bag(name=envelope.makerspace.name)}, recipient=envelope.recipient)
    return {"subject": message["subject"], "text": message["text_body"], "html": message["html_body"], "link": link}

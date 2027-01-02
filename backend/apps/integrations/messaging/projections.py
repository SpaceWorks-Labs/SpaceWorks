"""Reviewed scalar projections layered over the existing email event catalogue.

No email body is reused: those contain names, contacts, tokens and free text.
Unmapped events have no projection and therefore no addressed delivery.
"""
from django.utils.translation import gettext, gettext_noop
from apps.integrations.notification_catalog_money import REIMBURSEMENT_EVENTS, PAYOUT_EVENTS, template_key
from datetime import date, datetime
from decimal import Decimal

from django.core.exceptions import ValidationError

from apps.integrations.email_templates_registry import get_entry
from apps.integrations.notification_catalog import FEATURE_EVENTS
from apps.integrations.notification_catalog_events_programme import MENTOR_HELP_PERSONAL_EVENT

STREAMS = {"hardware_requests": "hardware", "members": "membership", "api_access": "api"}
AUDIENCES = {"member": "requester", "staff": "staff"}
HARDWARE_MEMBER_EVENTS = {
    "submitted": "request_received", "accepted": "request_accepted", "rejected": "request_rejected",
    "issued": "request_issued", "returned": "request_returned", "return_reminder": "return_reminder",
    "partially_returned": "request_returned", "closed_with_issue": "request_returned",
}
REVIEWED_KEYS = {
    "hardware_requests": ("request.id", "request.status", "request.return_due_at"),
    "printing": ("print_request.id", "print_request.status", "print_request.quantity"),
    "events": ("event.id", "event.status", "event.when", "registration.id", "registration.status"),
    "bookings": ("booking.id", "booking.status", "booking.when"),
    "maintenance": ("machine.id", "schedule.id", "schedule.next_due", "schedule.is_active", "log.id"),
    "members": ("request.id", "subject.id", "subject.status"),
    "payments": ("subject.id", "subject.status", "subject.amount", "subject.currency", "subject.due_date"),
    "stock": ("subject.id",),
    "certifications": ("subject.id", "subject.expires_at"),
    "devices": ("device.id", "device.status"),
}
# These families emit member inbox notices; operational stock/maintenance/devices do not.
MEMBER_FAMILIES = frozenset({"hardware_requests", "printing", "events", "bookings", "members", "payments", "certifications", "api_access"})
# Existing inbox adapters with no editable email registry entry. Only their reviewed
# identifiers are admitted; no adapter body, API label or resolution note is reused.
INBOX_ONLY_PROJECTIONS = {
    ("hardware_requests", "deposit_raised", audience): ("makerspace.name", "request.id")
    for audience in ("member", "staff")
}
INBOX_ONLY_PROJECTIONS.update({
    ("hardware_requests", "late_fee_raised", audience): ("makerspace.name", "request.id")
    for audience in ("member", "staff")
})
# Lane L15: staff-only loan charge notices (the payer's notice is the ledger's charge_raised).
INBOX_ONLY_PROJECTIONS.update({
    ("hardware_requests", event, "staff"): ("makerspace.name", "request.id")
    for event in ("rental_raised", "damage_charged", "lost_charged", "fees_waived")
})
# Lane L16: the technician send binds an approved WhatsApp template naming the space only.
INBOX_ONLY_PROJECTIONS[("maintenance", "repair_dispatched", "staff")] = ("makerspace.name",)
INBOX_ONLY_PROJECTIONS[("events", MENTOR_HELP_PERSONAL_EVENT, "member")] = ("makerspace.name",)
INBOX_ONLY_PROJECTIONS.update({
    ("hardware_requests", "back_available", "member"): ("makerspace.name",),
    ("api_access", "api_key_request_resolved", "member"): ("makerspace.name", "api_key_request.id", "api_key_request.status"),
    ("api_access", "api_key_request_resolved", "staff"): ("makerspace.name", "api_key_request.id", "api_key_request.status"),
})
# Open item A43: member notices that had inbox + email only. Addressed SMS/WhatsApp carry reviewed scalar ids
# alone (the space name and, where the notice names a loan, its request id) -- never a body, title or label.
# `maintenance.repair_closed` stays out: `maintenance` is not a member family, so its reporter notice is
# delivered through the hardware/bookings families' own `repair_closed` (decision 221f).
INBOX_ONLY_PROJECTIONS.update({
    ("hardware_requests", "renewed", "member"): ("makerspace.name", "request.id"),
    ("hardware_requests", "pickup_expiring", "member"): ("makerspace.name", "request.id"),
    ("hardware_requests", "repair_closed", "member"): ("makerspace.name",),
    ("bookings", "repair_closed", "member"): ("makerspace.name",),
    ("payments", "shop_order_collected", "member"): ("makerspace.name",),
})
# 0.12.0 notifications audit: the guardian's personal ask to sign (space name only: never the minor's name,
# age or any detail). It reaches SMS/WhatsApp only through the same consent, sender, platform-limit and
# switch checks as every addressed message. `hours_bank_low` and `attendance_replied` are staff notices with
# no email-registry entry and no entry here, so they have NO addressed projection by design.
INBOX_ONLY_PROJECTIONS[("members", "guardian_consent_requested", "member")] = ("makerspace.name",)
INBOX_ONLY_PROJECTIONS[("members", "details_needed", "member")] = ("makerspace.name",)  # join package, decision 10
INBOX_ONLY_PROJECTIONS[("members", "profile_opened", "member")] = ()
for _feature, _events in (("events", REIMBURSEMENT_EVENTS), ("payments", PAYOUT_EVENTS)):
    for _event in _events:
        _staff = _event in {"reimbursement.queue", "reimbursement.claim_submitted", "reimbursement.claim_appealed",
                            "event_payout.payee_review_required"}
        INBOX_ONLY_PROJECTIONS[(_feature, _event, "staff" if _staff else "member")] = ("makerspace.name",)


from apps.integrations.security_purpose import ALERT_EVENTS, AUTHORITY_EVENTS, BODY as SECURITY_BODY
from apps.integrations.notification_catalog_programme_updates import PROGRAMME_UPDATES, GALLERY_EVENTS
from apps.integrations.notification_catalog_outcomes import HARDWARE_EVENTS, BOOKING_EVENTS
for _feature, _events in (("events", PROGRAMME_UPDATES), ("hardware_requests", HARDWARE_EVENTS), ("bookings", BOOKING_EVENTS)):
    for _event in _events:
        if _event not in GALLERY_EVENTS:
            for _audience in (("member",) if _feature == "events" else ("member", "staff")):
                INBOX_ONLY_PROJECTIONS[(_feature, _event, _audience)] = ("makerspace.name",)
for _event in ALERT_EVENTS | AUTHORITY_EVENTS:
    INBOX_ONLY_PROJECTIONS[("api_access", _event, "member")] = ()


def email_event(feature, event, audience):
    if audience not in AUDIENCES or event not in FEATURE_EVENTS.get(feature, ()) or event == "broadcast":
        return None
    if audience == "member" and feature not in MEMBER_FAMILIES:
        return None
    key = HARDWARE_MEMBER_EVENTS.get(event) if feature == "hardware_requests" and audience == "member" else event
    if event in REIMBURSEMENT_EVENTS + PAYOUT_EVENTS:
        key = template_key(event)
    if feature == "hardware_requests" and event == "overdue_escalated" and audience == "staff":
        key = "return_reminder"
    return (STREAMS.get(feature, feature), AUDIENCES[audience], key) if key else None


def allowed_keys(feature, event, audience):
    if feature == "events" and event in GALLERY_EVENTS:
        return None  # decision 605(d): gallery receipts are inbox-only
    if (feature, event, audience) in INBOX_ONLY_PROJECTIONS:
        return INBOX_ONLY_PROJECTIONS[(feature, event, audience)]
    mapped = email_event(feature, event, audience)
    entry = get_entry(*mapped) if mapped else None
    if entry is None:
        return None
    declared = {item["name"] for item in entry.fields}
    reviewed = ("makerspace.name", *REVIEWED_KEYS.get(feature, ()))
    return tuple(key for key in reviewed if key in declared)


PROJECTION_KEYS = {(feature, event, audience): keys
    for feature, events in FEATURE_EVENTS.items() for event in events for audience in AUDIENCES
    if (keys := allowed_keys(feature, event, audience)) is not None}
EVENT_NAME_MAPPING = {key: email_event(*key) for key in PROJECTION_KEYS}
SMS_FAMILY_LABELS = {
    "api_access": gettext_noop("API access"),
    "bookings": gettext_noop("Bookings"),
    "certifications": gettext_noop("Certifications"),
    "devices": gettext_noop("Devices"),
    "events": gettext_noop("Events"),
    "hardware_requests": gettext_noop("Hardware requests"),
    "maintenance": gettext_noop("Maintenance"),
    "members": gettext_noop("Membership"),
    "payments": gettext_noop("Payments"),
    "printing": gettext_noop("Printing"),
    "stock": gettext_noop("Stock and procurement"),
}
SMS_UPDATE = gettext_noop("{makerspace.name}: an update about {feature}. Please check your account.")
SMS_GENERIC_UPDATE = gettext_noop("{makerspace.name}: there is an update. Please check your account.")
SMS_EVENT_TEXTS = {
    ("hardware_requests", "accepted"): gettext_noop("{makerspace.name}: hardware requests accepted. Please check your account."),
    ("bookings", "confirmed"): gettext_noop("{makerspace.name}: bookings confirmed. Please check your account."),
    # A guardian may know nothing else of the space: the text says why it reached them (never the minor).
    ("members", "guardian_consent_requested"): gettext_noop(
        "{makerspace.name}: your consent as a guardian is needed. Please sign in to read and sign it."),
}
SMS_DEFAULT_TEXTS = {
    key: SMS_EVENT_TEXTS.get(key[:2], SMS_UPDATE if key[0] in SMS_FAMILY_LABELS else SMS_GENERIC_UPDATE)
    for key in PROJECTION_KEYS if key[1] != MENTOR_HELP_PERSONAL_EVENT
}
for _key in PROJECTION_KEYS:
    if _key[1] in REIMBURSEMENT_EVENTS + PAYOUT_EVENTS:
        SMS_DEFAULT_TEXTS[_key] = gettext_noop("{makerspace.name}: a reimbursement record needs your attention. Sign in to review it.")


for _event in ALERT_EVENTS | AUTHORITY_EVENTS:
    SMS_DEFAULT_TEXTS[("api_access", _event, "member")] = SECURITY_BODY
for _key in PROJECTION_KEYS:
    if _key[1] in PROGRAMME_UPDATES:
        SMS_DEFAULT_TEXTS[_key] = gettext_noop("{makerspace.name}: an event record has an update. Sign in to review it.")
    elif _key[1] in HARDWARE_EVENTS + BOOKING_EVENTS:
        SMS_DEFAULT_TEXTS[_key] = gettext_noop("{makerspace.name}: a loan or booking record has an update. Sign in to review it.")


def project_context(feature, event, audience, context):
    keys = PROJECTION_KEYS.get((feature, event, audience))
    if keys is None:
        raise ValidationError(gettext("This lifecycle event/audience has no reviewed messaging projection."))
    result = {}
    for key in keys:
        value = context
        for part in key.split("."):
            value = value.get(part) if isinstance(value, dict) else getattr(value, part, None)
        if isinstance(value, (date, datetime)):
            value = value.isoformat()
        elif isinstance(value, Decimal):
            value = str(value)
        if value is None or isinstance(value, (str, int, float, bool)):
            result[key] = value[:500] if isinstance(value, str) else value
    return result


def render_sms(feature, event, audience, context):
    key = (feature, event, audience)
    if key not in SMS_DEFAULT_TEXTS or context.keys() - set(PROJECTION_KEYS[key]):
        raise ValidationError(gettext("Unreviewed messaging context."))
    template = SMS_DEFAULT_TEXTS[key]
    text = gettext(template)
    if template == SMS_UPDATE:
        text = text.replace("{feature}", gettext(SMS_FAMILY_LABELS[feature]))
    return text.replace("{makerspace.name}", str(context.get("makerspace.name") or "SpaceWorks"))

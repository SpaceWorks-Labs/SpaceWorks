"""Equipment email policy/content hooks used by shared resolution and transport.

Chat keeps the credential-free body persisted on the personal envelope.
"""
from apps.accounts import rbac, walk_in_contact
from apps.integrations.notification_rules import is_requester_muted
from apps.notifications.preferences import mandatory_email
from .models import HardwareRequest


def source_ready(envelope):
    """Keep chat independent once the resolver owns email-specific refusals."""
    if allowed(envelope) is not False:
        return True
    from apps.integrations import notification_resolution
    # Once installed, the channel resolver refuses email while allowing the
    # recipient's separately selected chat. Until then, refuse the whole intent.
    return getattr(notification_resolution, "EQUIPMENT_EMAIL_POLICY", None) is allowed


def allowed(envelope):
    """Return None for another lane's source; bool for equipment owner mail."""
    if envelope.audience != "requester":
        return None
    if envelope.source_kind == "hardware.request":
        from .notifications_p2_requests import KEYS
        if not mandatory_email(envelope.stream, envelope.event) and is_requester_muted(
            envelope.makerspace, "hardware", KEYS.get(envelope.event, envelope.event),
        ):
            return False
        row = rbac.scope_notification_policy(HardwareRequest.objects.all(),
            makerspace_id=envelope.makerspace_id).filter(pk=envelope.source_id,
            requester_id=envelope.recipient_id).first()
        if row is None or not row.requester_contact_email:
            return False
        return bool(row.requester_contact_verified or _confirmed_walk_in(row, envelope.recipient))
    if envelope.source_kind == "machines.service":
        return not is_requester_muted(envelope.makerspace, "printing", envelope.event)
    return None


def _confirmed_walk_in(row, recipient):
    """Decision 2133: this walk-in confirmed this very address, and the loan still carries it."""
    return bool(recipient.is_walk_in and row.requester_contact_email == recipient.email
                and walk_in_contact.confirmed(recipient))


def proven_address(envelope):
    """An existing contact proof can prove the SAME owner's mailbox, never another."""
    if envelope.source_kind not in {"hardware.request", "hardware.loan_reminder"} or envelope.audience != "requester":
        return False
    rows = rbac.scope_notification_policy(HardwareRequest.objects.all(),
        makerspace_id=envelope.makerspace_id).filter(pk=envelope.source_id, requester_id=envelope.recipient_id)
    if envelope.recipient.is_walk_in:
        own = rows.first()
        if own and _confirmed_walk_in(own, envelope.recipient):
            return True
    rows = rows.filter(requester_contact_verified=True)
    if not envelope.recipient.email_verified_at:
        # Direct and QR issues copy the account address. The snapshot alone cannot prove it.
        rows = rows.filter(public_tool_loan__isnull=True)
    row = rows.first()
    # Scoped PII is ciphertext in SQL; the model accessor decrypts this owned row.
    return bool(row and row.requester_contact_email == envelope.recipient.email)


def render_email(envelope, fallback):
    """Rebuild legacy tracking mail only at the email transport, including retries."""
    if envelope.source_kind != "machines.service" or envelope.audience != "requester":
        return fallback
    from apps.machines.models import MachineServiceRequest
    from apps.machines.service_printing_emails import _is_printer_request, _requester_render, REQUESTER_EVENTS
    from .notifications_p2 import content
    row = rbac.scope_notification_policy(MachineServiceRequest.objects.all(),
        makerspace_id=envelope.makerspace_id).select_related(
        "queue__machine_type", "bucket__machine__machine_type", "requester").filter(pk=envelope.source_id).first()
    # Failed/collected/reprinted are new requester messages and have no legacy
    # requester template; keep their safe generic content.
    if row is None or not _is_printer_request(row) or envelope.event not in REQUESTER_EVENTS - {"failed", "collected", "reprinted"}:
        return fallback
    _, rendered = _requester_render(envelope.event, row)
    return content(rendered) if rendered else fallback

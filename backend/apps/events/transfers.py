"""Ticket transfers (release 2 L6, G32): hand a confirmed ticket to someone else.

Allowed only when the space has `events.transfers` on, the organiser allows transfers on
this event, the registration is confirmed and the transfer cutoff has not passed
(`transfer_not_allowed` otherwise). The sender names an email; the recipient gets a
single-use link (stored as a SHA-256 digest), signs in with that verified address and
accepts. Then, under the event write boundary, the registration moves to the recipient:
contact details from their account, a rotated check-in credential (the old QR stops
working), the old event ID card revoked and a new one issued to them, and any live
certificate revoked. The money stays with whoever paid; nobody is registered without
an account.
"""

from django.utils.translation import gettext
import secrets
from datetime import timedelta
from uuid import uuid4

from django.conf import settings
from django.utils import timezone

from apps.audit.services import record

from .host_waivers import stamp_host_waiver
from .models import EventRegistration, EventTicketTransfer
from .orders_attendees import token_digest
from .orders_errors import OrderRefused
from .services_registration_preparation import attach_answers
from .services_write_boundary import event_write
from .transfer_recipient import (
    clear_personal, consent_and_answers, prepared_answers, require_can_receive, require_nothing_owed,
)

OFFER_DAYS = 7


def transfer_window_open(registration, settings_row, *, flag="transfers_allowed"):
    event = registration.event
    cutoff = event.starts_at - timedelta(hours=settings_row.transfer_cutoff_hours or 0)
    return bool(getattr(settings_row, flag) and event.status == event.Status.PUBLISHED
                and registration.status == EventRegistration.Status.REGISTERED and timezone.now() < cutoff)


def require_transfers(registration, *, flag="transfers_allowed"):
    from .feature_gates import require_feature
    from .orders_quote import sales_settings
    require_feature(registration.event, "events.transfers")
    if not transfer_window_open(registration, sales_settings(registration.event), flag=flag):
        raise OrderRefused("transfer_not_allowed", gettext("This ticket cannot be transferred or changed now."))


def transfer_state(registration):
    """What the ticket page may offer, by the same checks that decide an offer: a person is never
    asked for an address and then refused (journeys-leads-2 F5)."""
    from apps.makerspaces.guards import SurfaceOff
    try:
        require_transfers(registration)
        require_nothing_owed(registration)
    except OrderRefused as exc:
        return "payment_due" if exc.code == "payment_settlement_pending" else "unavailable"
    except SurfaceOff:
        return "unavailable"
    return "allowed"


def accept_url(token, space):
    from apps.makerspaces.website_directory import public_url
    return public_url(space, "member", f"ticket-transfers/{token}")


def offer_transfer(registration, *, actor, to_email):
    return offer_transfer_once(registration, actor=actor, to_email=to_email)[0]


@event_write
def offer_transfer_once(registration, *, actor, to_email, key=None):
    """Offer the ticket; returns `(transfer, replayed)`. With an Idempotency-Key (`SubmissionKey`), a
    retry returns the first transfer and sends no second email (line-web-02-r3 F1)."""
    from django.core.validators import validate_email
    from apps.audit.models import AuditLog
    from apps.hardware_requests.submission_idempotency import IdempotencyKeyReused
    row = EventRegistration.objects.select_for_update(of=("self",)).select_related("event__makerspace").get(pk=registration.pk)
    if row.member_id != actor.pk:
        raise OrderRefused("transfer_not_allowed", gettext("Only the ticket holder can transfer it."))
    if key is not None:
        prior = AuditLog.objects.filter(makerspace=row.event.makerspace, actor=actor,
                                        action="event.ticket_transfer_offered",
                                        meta__idempotency_key_fingerprint=key.key).first()
        if prior is not None:
            if prior.meta.get("idempotency_payload_fingerprint") != key.payload:
                raise IdempotencyKeyReused()
            return EventTicketTransfer.objects.get(pk=prior.meta["transfer_id"], registration=row), True
    require_transfers(row)
    require_nothing_owed(row)
    email = (to_email or "").strip().lower()
    validate_email(email)
    if email == (actor.email or "").strip().lower():
        raise OrderRefused("transfer_not_allowed", gettext("Choose someone else to receive the ticket."))
    now = timezone.now()
    EventTicketTransfer.objects.select_for_update().filter(registration=row, status="pending").update(
        status=EventTicketTransfer.Status.CANCELLED, decided_at=now)
    token = secrets.token_urlsafe(32)
    transfer = EventTicketTransfer.objects.create(
        makerspace=row.event.makerspace, registration=row, from_member=actor, to_email=email,
        token_digest=token_digest(token), expires_at=min(now + timedelta(days=OFFER_DAYS), row.event.starts_at))
    record(actor, "event.ticket_transfer_offered", makerspace=row.event.makerspace, target=row,
           meta={"registration_id": row.pk, "transfer_id": transfer.pk,
                 "idempotency_key_fingerprint": key.key if key else None,
                 "idempotency_payload_fingerprint": key.payload if key else None})
    send_offer(transfer, token)
    return transfer, False


@event_write
def cancel_transfer(registration, *, actor):
    """The holder takes a waiting offer back: the emailed link stops working and the ticket stays theirs.

    Works after the cutoff and with `events.transfers` off, because it only removes a way to lose the
    ticket. Repeating it is harmless (screens-05-r2 F3).
    """
    row = EventRegistration.objects.select_for_update(of=("self",)).select_related("event__makerspace").get(pk=registration.pk)
    if row.member_id != actor.pk:
        raise OrderRefused("transfer_not_allowed", gettext("Only the ticket holder can transfer it."))
    transfer = EventTicketTransfer.objects.select_for_update().filter(registration=row, status="pending").first()
    if transfer is None:
        return None
    transfer.status, transfer.decided_at = EventTicketTransfer.Status.CANCELLED, timezone.now()
    transfer.save(update_fields=["status", "decided_at"])
    record(actor, "event.ticket_transfer_cancelled", makerspace=row.event.makerspace, target=row,
           meta={"registration_id": row.pk, "transfer_id": transfer.pk})
    return transfer


def send_offer(transfer, token):
    from apps.operations.notifications_p2 import direct_mail_unless_routed
    from apps.makerspaces.local_time import to_local
    event, space = transfer.registration.event, transfer.makerspace
    sender = transfer.from_member.display_name or transfer.from_member.get_full_name() or gettext("Someone")
    text = gettext("{sender} wants to pass their ticket for {title} at {space} to you.\n"
                   "Sign in or create your account with this email address, then accept it here:\n"
                   "{url}\nThe offer ends on {date}.\n").format(
        sender=sender, title=event.title, space=space.name, url=accept_url(token, space),
        date=f"{to_local(space, transfer.expires_at):%d %b %Y}")
    direct_mail_unless_routed(space=space, source_kind="events.ticket_transfer", row=transfer,
                              revision=transfer.token_digest[:16], event="ticket_transfer_received", owner=None,
                              to_email=transfer.to_email, subject=gettext('A ticket to {title} for you').format(title=event.title), text=text,
                              stream="events", audience="requester", feature="", persist_body=False,
                              address_owner=False)


def find_offer(token):
    transfer = (EventTicketTransfer.objects.select_related("registration__event__makerspace", "from_member")
                .filter(token_digest=token_digest(token), status="pending", expires_at__gt=timezone.now()).first()
                if token and len(str(token)) <= 128 else None)
    if transfer is None:
        if token and len(str(token)) <= 128 and EventTicketTransfer.objects.filter(
                token_digest=token_digest(token), status="cancelled").exists():
            raise OrderRefused("claim_invalid", gettext("The sender cancelled this ticket offer."), reason="cancelled")
        raise OrderRefused("claim_invalid", gettext("This transfer link is not valid any more."))
    return transfer


def open_offer(token, user):
    """The offer this link still makes, or the one `user` already accepted and holds (a retry after a lost answer)."""
    try:
        return find_offer(token)
    except OrderRefused:
        taken = (EventTicketTransfer.objects.select_related("registration__event__makerspace", "from_member")
                 .filter(token_digest=token_digest(token), status="accepted", accepted_by=user,
                         registration__member=user).first() if token and len(str(token)) <= 128 else None)
        if taken is None:
            raise
        return taken


def accept(token, *, user, values=None):
    transfer = open_offer(token, user)
    if transfer.status == "accepted":
        return transfer.registration
    # The valid bearer establishes link standing. Check metadata prerequisites
    # before reading the encrypted recipient address or consulting its broker.
    event = transfer.registration.event
    from apps.makerspaces.platform import module_enabled
    from apps.presence.guard import MemberPresenceRequired
    if event.registration_audience == "members" and not all(
            module_enabled(event.makerspace, key) for key in ("membership", "member_accounts")):
        raise MemberPresenceRequired()
    with prepared_answers(event, user, values or {}):
        return _accept(transfer.registration, member=user, actor=user, transfer_id=transfer.pk,
                       transfer_token_digest=token_digest(token), values=values or {})


def require_recipient(transfer, user):
    email = (user.email or "").strip().lower()
    if not email or not getattr(user, "email_verified_at", None) or email != transfer.to_email:
        raise OrderRefused("claim_email_mismatch", gettext("Sign in with the verified email address the ticket was sent to."))


@event_write
def _accept(registration, *, member, actor, transfer_id, transfer_token_digest, values=None):
    from .registration_access import require_registration_access
    transfer = EventTicketTransfer.objects.select_for_update().get(pk=transfer_id, registration_id=registration.pk)
    row = EventRegistration.objects.select_for_update(of=("self",)).select_related("event__makerspace").get(pk=registration.pk)
    if (transfer.status != "pending" or row.member_id != transfer.from_member_id
            or transfer.token_digest != transfer_token_digest or transfer.expires_at <= timezone.now()):
        raise OrderRefused("claim_invalid", gettext("This transfer is no longer open."))
    require_transfers(row)
    event = row.event
    require_nothing_owed(row)
    require_registration_access(event, member)
    require_recipient(transfer, actor)
    require_can_receive(row, member)
    waiver, answers = consent_and_answers(event, member, actor, values or {})
    _revoke_transferred_pass(event, row)
    cleared = clear_personal(row, actor=actor)
    row.custom_answers = answers
    row.registered_via_makerspace = event.makerspace  # the new holder's member area is the host's
    _move(row, member, [*cleared, "registered_via_makerspace"])
    stamp_host_waiver(row, waiver, actor=actor, via=event.makerspace, event=event)
    attach_answers(event, row)
    rotate_credentials(event, row, actor=actor)
    from .guest_pass_adapter import schedule_event_pass
    schedule_event_pass(row.pk)
    transfer.status, transfer.accepted_by, transfer.decided_at = "accepted", member, timezone.now()
    transfer.save(update_fields=["status", "accepted_by", "decided_at"])
    record(actor, "event.ticket_transferred", makerspace=event.makerspace, target=row,
           meta={"registration_id": row.pk, "transfer_id": transfer.pk, "from_member_id": transfer.from_member_id})
    from .notices_transfer import transfer_accepted_notice
    transfer_accepted_notice(transfer)
    return row


def _revoke_transferred_pass(event, registration):
    from django.db.models import Q
    from apps.makerspaces.guest_pass_lifecycle import revoke_pass
    from apps.makerspaces.models import GuestPass
    from .guest_pass_adapter import TRANSFER_REASON, operation_id

    base = operation_id(event.pk, registration.pk)
    rows = GuestPass.objects.select_for_update().filter(
        Q(operation_id=base) | Q(operation_id__startswith=f"{base}-g"),
        makerspace_id=event.makerspace_id, holder_id=registration.member_id,
        kind=GuestPass.Kind.EVENT, status__in=GuestPass.LIVE_STATUSES,
    ).order_by("pk")
    for guest_pass in rows:
        revoke_pass(None, guest_pass, reason=TRANSFER_REASON)


def _move(row, member, cleared=()):
    from .services_calendar import calendar_registration_changed
    row.member = member
    row.name = member.display_name or member.get_full_name() or member.username
    row.email = (member.email or "").strip().lower()
    row.phone = member.phone or ""
    fields = ["member", "name", "email", "phone", "version", *cleared]
    if settings.PII_ENCRYPTION_ENABLED:
        from apps.encryption.blind_index import active_generation, event_email_hash
        generation = active_generation()
        row.email_hash_generation = generation
        row.email_exact_hash = event_email_hash(row.email, generation=generation.generation,
                                                makerspace_id=row.event.makerspace_id, event_id=row.event_id)
        fields += ["email_hash_generation", "email_exact_hash"]
    row.version += 1
    row.save(update_fields=fields)
    seat = getattr(row, "order_seat", None)
    if seat is not None:
        seat.attendee_email = row.email
        seat.save(update_fields=["attendee_email"])
    calendar_registration_changed(row)


def rotate_credentials(event, row, *, actor):
    """The old holder's QR, ID card and certificates stop working; the new holder's start."""
    if row.credential_mode == "v2":
        from .credentials.preparation import prepared_issue
        from .credentials.workflow import issue_locked
        issue_locked(event, row, actor=actor, rotate=True, prepared=prepared_issue(event.pk, row.pk))
    elif row.credential_mode == "legacy":
        row.checkin_token = uuid4()
        row.save(update_fields=["checkin_token"])
        record(actor, "event.credential_revoked", makerspace=event.makerspace, target=row,
               meta={"registration_id": row.pk, "reason": "transferred"})
    from .models import EventIdCard
    from .id_cards import _revoke_locked, reconcile_event
    for card in EventIdCard.objects.select_for_update().filter(registration=row, status="active"):
        _revoke_locked(actor, card, "Ticket transferred.")
        from apps.card_designs.lifecycle import on_revoke
        on_revoke("event_card", card)
    reconcile_event(event.pk, actor)
    from .models_certificates import EventAttendanceCertificate
    from .certificates.lifecycle import revoke_locked
    for certificate in EventAttendanceCertificate.objects.select_for_update().filter(registration=row,
                                                                                     status="active"):
        revoke_locked(event, certificate, actor=actor, reason="staff_revoked")

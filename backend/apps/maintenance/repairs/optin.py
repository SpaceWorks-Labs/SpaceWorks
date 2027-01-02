"""The one-time opt-in link that records a technician's chat consent (#128 C-4).

Staff create a link (valid 7 days; only its digest is stored) and it is emailed to the
technician. Opening it, the technician agrees to WhatsApp and/or SMS on the number the
space holds for them; sending `/start <code>` to the space's Telegram bot records the
private chat to use. Each consent is timestamped on the contact and audited. Email needs
no opt-in: it is always the first channel.
"""

import hashlib
import secrets
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound, ValidationError

from apps.audit import services as audit
from apps.makerspaces.servability import is_servable, request_scope, servable_queryset
from apps.space_controls.errors import SpaceSuspended
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed, SourceMigrationGateUnavailable
from config.locale_resolution import override_for

LIFETIME = timedelta(days=7)


def _legacy_digest(token):
    return hashlib.sha256(str(token).encode()).hexdigest()


def digest(token):
    return _legacy_digest(f"technician-opt-in-v2:{token}")


def _telegram_consumed_digest(token):
    return _legacy_digest(f"technician-telegram-consumed:{token}")


def telegram_command(contact, token):
    """Offer the command only while this proof can bind a Telegram chat."""
    if contact.opt_in_digest == digest(token):
        return f"/start {token}"
    return None


@transaction.atomic
def create_link(actor, contact):
    from apps.makerspaces.website_directory import public_url
    from . import services_contacts
    from apps.core.lock_order import lock_makerspaces

    services_contacts._require(actor, contact.makerspace_id)
    lock_makerspaces((contact.makerspace_id,), role="write", serialize=True, for_pii=True)
    contact = type(contact).objects.select_for_update(of=("self",)).get(
        pk=contact.pk, makerspace_id=contact.makerspace_id,
    )
    if contact.is_archived:
        raise ValidationError({"detail": gettext("This technician is archived.")})
    token = secrets.token_urlsafe(24)
    contact.opt_in_digest, contact.opt_in_expires_at = digest(token), timezone.now() + LIFETIME
    contact.save(update_fields=["opt_in_digest", "opt_in_expires_at", "updated_at"])
    url = public_url(contact.makerspace, "technician-opt-in", token)
    emailed = _email_link(contact, url, token)
    audit.record(actor, "technician.opt_in_link_created", makerspace=contact.makerspace, target=contact,
                 meta={"contact_id": contact.pk, "emailed": emailed})
    return {"url": url, "telegram_start": f"/start {token}", "expires_at": contact.opt_in_expires_at,
            "emailed": emailed}


def _email_link(contact, url, token):
    from .notify import _email
    if not contact.email:
        return False
    with override_for(user=contact.person, makerspace=contact.makerspace):
        subject = gettext("Get repair requests by chat")
        body = gettext(
            "{space} would like to send you repair requests.\n\n"
            "Open this link to choose WhatsApp or SMS: {url}\n"
            "For Telegram, send this message to the space's Telegram bot: {command}\n\n"
            "The link works for 7 days. You can always be reached by email."
        ).format(space=contact.makerspace.name, url=url, command=f"/start {token}")
    return bool(_email(contact.makerspace, contact.email, subject, body,
                       event="technician_opt_in", feature="maintenance"))


def _contacts_for_token(token, *, telegram=False):
    from apps.maintenance.models import TechnicianContact

    if not token:
        return TechnicianContact.objects.none()
    digests = [digest(token), _telegram_consumed_digest(token)]
    if not telegram:
        # A legacy link is still a web proof. Its Telegram consumption cannot be established.
        digests.append(_legacy_digest(token))
    # A bearer link uses public servability even when the caller has a staff session.
    with request_scope():
        return servable_queryset(TechnicianContact.objects.all(), relation="makerspace").filter(
            opt_in_digest__in=digests, opt_in_expires_at__gt=timezone.now(), is_archived=False,
        )


def makerspace_for_token(token):
    return _contacts_for_token(token).values_list("makerspace_id", flat=True).first()


def _invalid_link():
    return NotFound({"detail": gettext("This opt-in link is invalid or has expired."), "code": "opt_in_invalid"})


def _locked_contact_for_token(token, rows, *, telegram):
    from apps.encryption.write_fence import assert_mapped_write_allowed
    from apps.tenant_migration.gate_runtime import assert_write_allowed

    target = rows.values_list("pk", "makerspace_id").first()
    if target is None:
        raise _invalid_link()
    contact_id, makerspace_id = target
    from apps.core.lock_order import lock_makerspace_rows

    try:
        assert_mapped_write_allowed(makerspace_id)
        lock_makerspace_rows((makerspace_id,), role="write", no_key=True).first()
    except (NotFound, SpaceSuspended) as exc:
        raise _invalid_link() from exc
    contact = (
        _contacts_for_token(token, telegram=telegram)
        .select_related("makerspace")
        .select_for_update(of=("self",), no_key=True)
        .filter(pk=contact_id, makerspace_id=makerspace_id)
        .first()
    )
    with request_scope():
        if contact is None or not is_servable(contact.makerspace):
            raise _invalid_link()
    try:
        # Space controls can change while this request waits on the makerspace row.
        assert_write_allowed(makerspace_id)
    except SpaceSuspended as exc:
        raise _invalid_link() from exc
    return contact


def contact_for_token(token, *, lock=False, telegram=False):
    rows = _contacts_for_token(token, telegram=telegram)
    if lock:
        return _locked_contact_for_token(token, rows, telegram=telegram)
    contact = rows.select_related("makerspace").first()
    if contact is None:
        raise _invalid_link()
    return contact


@transaction.atomic
def accept(token, channels):
    """The technician's own consent from the web page: WhatsApp and/or SMS."""
    try:
        contact = contact_for_token(token, lock=True)
    except (SourceMigrationGateClosed, SourceMigrationGateUnavailable) as exc:
        raise _invalid_link() from exc
    if not isinstance(channels, (list, tuple)) or not channels or any(
        channel not in ("whatsapp", "sms") for channel in channels
    ):
        raise ValidationError({"channels": gettext("Choose WhatsApp, SMS or both.")})
    channels = set(channels)
    if not contact.phone:
        raise ValidationError({"channels": gettext("The space has no phone number for you yet.")})
    existing = set(contact.channels or ())
    changed = [channel for channel in sorted(channels)
               if channel not in existing or getattr(contact, f"{channel}_opted_in_at") is None]
    if not changed:
        return contact
    now = timezone.now()
    for channel in changed:
        setattr(contact, f"{channel}_opted_in_at", now)
    contact.channels = sorted(set(contact.channels or ["email"]) | channels | {"email"})
    contact.save()
    audit.record(None, "technician.opted_in", makerspace=contact.makerspace, target=contact,
                 meta={"contact_id": contact.pk, "channels": changed})
    return contact


def telegram_start(code, chat_id):
    """Called from the Telegram webhook's private `/start <code>` path after the secret
    header was verified; a code that is not a live opt-in link is ignored."""
    try:
        with transaction.atomic():
            contact = contact_for_token(code, lock=True, telegram=True)
            chat_id = str(chat_id)
            consumed_digest = _telegram_consumed_digest(code)
            if contact.opt_in_digest == consumed_digest:
                return bool(contact.telegram_opted_in_at and contact.telegram_chat_id == chat_id)
            contact.telegram_chat_id, contact.telegram_opted_in_at = chat_id, timezone.now()
            # Consume the Telegram proof while keeping the web consent link usable.
            contact.opt_in_digest = consumed_digest
            contact.channels = sorted(set(contact.channels or ["email"]) | {"email", "telegram"})
            contact.save(update_fields=["telegram_chat_id", "telegram_opted_in_at", "opt_in_digest", "channels", "updated_at"])
            audit.record(None, "technician.opted_in", makerspace=contact.makerspace, target=contact,
                         meta={"contact_id": contact.pk, "channels": ["telegram"]})
            return True
    except NotFound:
        return False

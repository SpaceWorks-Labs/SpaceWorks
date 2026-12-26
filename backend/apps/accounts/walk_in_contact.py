"""A walk-in confirms the address they gave at the desk, for loan mail only (decision 2133, persona-fx-borrowers F1).

A typed address is never proof of a mailbox, so loan mail to it stays off. When a space records a walk-in with an
address, or lends to one, that address gets one mail with a signed link for 14 days. Opening it and pressing the
button records that this person confirmed this address. Nothing else changes: no account, no password, and
``email_verified_at`` stays empty, because sign-in must never rest on it.

The record is the append-only audit entry. It names a keyed digest of the address, never the address, so a changed
address no longer matches and needs its own confirmation.
"""
import logging
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.utils.translation import gettext
from rest_framework import serializers

from apps.accounts.models import User
from apps.accounts.staff_identity import is_person
from apps.audit import services as audit
from apps.core.lock_order import lock_makerspace

logger = logging.getLogger(__name__)
SALT = "accounts.walk_in_contact.v1"
MAX_AGE = 14 * 24 * 3600
SENT = "member.walk_in_contact_link_sent"
CONFIRMED = "member.walk_in_contact_confirmed"


def address_digest(value):
    return salted_hmac(SALT, (value or "").strip().casefold()).hexdigest()[:32]


def _entries(action, user):
    from apps.audit.models import AuditLog
    return AuditLog.objects.filter(action=action, target_type=user._meta.label_lower, target_id=str(user.pk),
                                   meta__address_digest=address_digest(user.email))


def confirmed(user):
    """This walk-in confirmed the address the record holds now."""
    return bool(user.is_walk_in and (user.email or "").strip() and _entries(CONFIRMED, user).exists())


def offer(actor, makerspace, user):
    """Send the link once per address while it is live. Call inside the transaction that records the walk-in or loan."""
    from apps.makerspaces.platform import module_enabled
    if not user.is_walk_in or not (user.email or "").strip() or not module_enabled(makerspace, "email") or confirmed(user):
        return False
    if _entries(SENT, user).filter(created_at__gt=timezone.now() - timedelta(seconds=MAX_AGE)).exists():
        return False
    audit.record(actor, "member.walk_in_contact_link_sent", makerspace=makerspace, target=user,
                 meta={"address_digest": address_digest(user.email)})
    transaction.on_commit(lambda: _mail(makerspace, user))
    return True


def _pages(makerspace):
    """(where the confirm page is, where the space's privacy notice is), on the space's own verified address."""
    if makerspace.frontend_domain and makerspace.frontend_domain_status == makerspace.DomainStatus.VERIFIED:
        base = f"https://{makerspace.frontend_domain}"
        return base, f"{base}/privacy"
    base = (settings.PUBLIC_APP_BASE_URL or "").rstrip("/")
    return base, f"{base}/m/{makerspace.slug}/privacy"


def _mail(makerspace, user):
    """Never raises: the handout is recorded whether or not the mail goes out."""
    from apps.integrations.dispatch import dispatch_email
    from config.locale_resolution import override_for
    try:
        base, privacy = _pages(makerspace)
        token = signing.dumps({"u": user.pk, "s": makerspace.pk, "a": address_digest(user.email)}, salt=SALT)
        with override_for(None, makerspace):
            subject = gettext("Confirm this address to get loan reminders from %(space)s") % {"space": makerspace.name}
            text = gettext(
                "%(space)s wrote down this e-mail address at the desk. Confirm it to get receipts and reminders for "
                "what you borrow:\n%(link)s\nThe link works once and for 14 days. If you did not give "
                "%(space)s this address, ignore this message and we send no loan mail to it.\n\n"
                "%(space)s stores your name and contact to track your loans. You can ask for deletion at the desk. "
                "Privacy notice: %(privacy)s"
            ) % {"space": makerspace.name, "link": f"{base}/confirm-contact#token={token}", "privacy": privacy}
        dispatch_email(to_email=user.email, subject=subject, text_body=text, makerspace=makerspace,
                       stream="account", event="walk_in_contact_link", audience="requester", persist_body=False, sync=True)
    except Exception as exc:  # no exception text: provider failures can carry credentials
        logger.error("walk_in_contact_email_failed", extra={"user_id": user.pk, "error_class": type(exc).__name__})


def confirm(token):
    """Record the confirmation once and return the space's name. One answer covers every link that no longer works."""
    from apps.makerspaces.models import Makerspace
    from apps.makerspaces.servability import is_servable
    from apps.tenant_migration.gate_runtime import tenant_write
    invalid = serializers.ValidationError({"code": "contact_link_invalid", "detail": gettext(
        "This link has been used or is no longer valid. Ask at the desk if you still want loan reminders.")})
    try:
        data = signing.loads(token, salt=SALT, max_age=MAX_AGE)
        user_id, space_id, digest = int(data["u"]), int(data["s"]), str(data["a"])
    except (signing.BadSignature, KeyError, TypeError, ValueError):
        raise invalid from None
    # The route names no space, so the closed-space rules are asked here: paused, read-only or moving refuses.
    with tenant_write(space_id):
        try:
            makerspace = lock_makerspace(space_id, role="write", no_key=True)
            user = User.objects.select_for_update().get(pk=user_id)
        except (Makerspace.DoesNotExist, User.DoesNotExist):
            raise invalid from None
        if (not is_servable(makerspace) or not is_person(user) or not user.is_active or not user.is_walk_in
                or address_digest(user.email) != digest or confirmed(user)):
            raise invalid
        audit.record(None, "member.walk_in_contact_confirmed", makerspace=makerspace, target=user,
                     meta={"address_digest": digest})
    return makerspace.name

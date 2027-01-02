"""Changing the e-mail address of one's own account (decision 2263d; `docs/flows/change-email.md`).

``request_change`` mails a signed link to the NEW address; ``confirm`` takes it from the same signed-in
person and moves the address. The token keeps no row: it is bound to the account, its password, its
current address and its credential generation, so any of these changing (the change itself, a password
change, "sign out everywhere", "this wasn't me") ends every link still out.

A taken address gives the caller the same answer; the mail to that address then says so instead of
carrying a link. The OLD address gets the "this wasn't me" alert, whose link brings it back (``restore``).
Going back to an earlier address counts as using its link (``email_change_undo``).
"""

from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.utils.translation import gettext
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from apps.accounts import audit_events, device_memory, email_change_mail, email_change_undo, security_alerts
from apps.accounts.credential_revocation import revoke_sessions_only
from apps.core.lock_order import enter_pii_fence
from apps.accounts.models import User
from apps.accounts.password_reset_crypto import credential_fingerprint
from apps.accounts.principal_guards import is_anonymous_requester
from apps.accounts.services_registration_release import (
    SELF_REGISTRATION_HOLD_TTL, _normalize_email, _release_self_registration, _self_registration_is_releasable,
)
from apps.accounts.staff_identity import account_q, has_elevated_authority, is_person
from apps.makerspaces.limits import reserve_platform_otp_quota

LINK_TTL = timedelta(hours=1)
TOKEN_SALT = "accounts.email_change"


class EmailChangeUnavailable(APIException):
    status_code = 503

    def __init__(self):
        super().__init__({"detail": gettext("E-mail is not set up here, so your address can't be changed right now."),
                          "code": "email_unavailable"})


class EmailChangeLinkInvalid(ValidationError):
    """One answer for every refused link, so it never says whether the address was taken meanwhile."""

    def __init__(self):
        super().__init__({"detail": gettext("This link has expired or belongs to another account."),
                          "code": "email_change_link_invalid"})


def _require_own_account(user):
    if not is_person(user) or user.is_walk_in or is_anonymous_requester(user):
        raise PermissionDenied(gettext("The e-mail address of this account can't be changed here."))


def _proof(user, generation):
    """What the link was asked for with; computed for the generation given, since confirming moves it on by one."""
    from copy import copy

    then = copy(user)
    then.credential_generation = generation
    return credential_fingerprint(then, _normalize_email(user.email))


def _holder(user, address):
    return User.objects.filter(account_q(), email__iexact=address).exclude(pk=user.pk).first()


def _abandoned(holder, now):
    return _self_registration_is_releasable(holder, now + SELF_REGISTRATION_HOLD_TTL)


def _blocks(holder, now):
    """An account that never confirmed this address does not keep it from whoever does (decision 2307).

    A confirmed holder keeps it. So does one with staff authority: its address is where its way back goes, and
    a member's proof must never take that away.
    """
    if holder is None or _abandoned(holder, now):
        return False
    return holder.email_verified_at is not None or has_elevated_authority(holder)


def _give_up_address(holder, now):
    """Clear an address the locked holder never confirmed. The account stays as it is otherwise."""
    from apps.accounts.models import EmailVerificationChallenge

    address = holder.email
    EmailVerificationChallenge.objects.filter(user=holder, consumed_at__isnull=True).update(consumed_at=now)
    holder.email = ""
    holder.save(update_fields=["email"])
    audit_events.record_auth_event(None, "auth.email_given_up", target=holder,
                                   meta={"email_hash": audit_events.fingerprint(address)})


def request_change(user, address):
    """Mail the new address. The caller proved recent sign-in; nothing on the account changes yet."""
    from apps.integrations.email import email_enabled

    _require_own_account(user)
    address = _normalize_email(address)
    if address == _normalize_email(user.email):
        raise ValidationError({"email": gettext("This is already the address of your account.")})
    if not email_enabled():
        raise EmailChangeUnavailable()
    link = None
    if not _blocks(_holder(user, address), timezone.now()):
        token = signing.dumps({"u": user.pk, "e": address, "p": _proof(user, user.credential_generation)}, salt=TOKEN_SALT)
        link = f"{(settings.PUBLIC_APP_BASE_URL or '').rstrip('/')}/security/email#token={token}"
    audit_events.record_auth_event(user, "auth.email_change_requested", target=user,
                                   meta={"email_hash": audit_events.fingerprint(address)})
    # The same refusal whether the address is free or taken, so it tells the caller nothing about the address.
    if not (reserve_platform_otp_quota()
            and email_change_mail.send(user, address, link, minutes=int(LINK_TTL.total_seconds() // 60))):
        raise EmailChangeUnavailable()


def _payload(user, token):
    try:
        data = signing.loads(token, salt=TOKEN_SALT, max_age=LINK_TTL)
    except (signing.BadSignature, TypeError, ValueError):
        raise EmailChangeLinkInvalid() from None
    if (not isinstance(data, dict) or data.get("u") != user.pk or not isinstance(data.get("e"), str)
            or not isinstance(data.get("p"), str)):
        raise EmailChangeLinkInvalid()
    return data["e"], data["p"]


def _take(user, address, now):
    """Give a locked account an address its owner just proved; False when another account keeps it."""
    holder = _holder(user, address)
    if holder is not None:
        holder = User.objects.select_for_update().get(pk=holder.pk)
        if _normalize_email(holder.email) != address:
            holder = None  # it left the address while we waited for its row
    if holder is not None:
        if _blocks(holder, now):
            return False
        if _abandoned(holder, now):
            _release_self_registration(holder, now)
        else:
            _give_up_address(holder, now)
    before = user.email
    try:
        with transaction.atomic():
            user.email = address
            user.save(update_fields=["email"])
    except IntegrityError:
        user.email = before
        return False
    # save() clears the stamp of a changed address, so it is written after it, as at sign-up.
    User.objects.filter(pk=user.pk).update(email_verified_at=now)
    user.email_verified_at = now
    return True


def confirm(user, token, request):
    """Move the address and end every session, this one included. Returns the new address."""
    _require_own_account(user)
    address, proof = _payload(user, token)
    device = device_memory.lookup(request, user)
    now = timezone.now()
    with transaction.atomic():
        # An abandoned sign-up that held the address is saved below; the privacy fence comes first.
        enter_pii_fence(())
        # Shared credential lock order: revoke before taking the account row.
        revoke_sessions_only(user, reason="account.email_changed", actor=user)
        locked = User.objects.select_for_update(no_key=True).get(pk=user.pk)  # the lock the revocation took
        _require_own_account(locked)
        if (not locked.is_active or locked.deletion_requested_at is not None
                or not constant_time_compare(proof, _proof(locked, locked.credential_generation - 1))):
            raise EmailChangeLinkInvalid()
        # Only a proven old address may undo the change: an unproven one could be a stranger's.
        left = _normalize_email(locked.email)
        previous = left if locked.email_verified_at else ""
        if not _take(locked, address, now):
            raise EmailChangeLinkInvalid()
        device_memory.restore(device)
        audit_events.record_auth_event(locked, "auth.email_changed", target=locked, meta={
            "email_hash": audit_events.fingerprint(address), "previous_email_hash": audit_events.fingerprint(previous)})
        audit_events.record_auth_event(locked, "member.email_verified", target=locked,
                                       meta={"email_hash": audit_events.fingerprint(address)})
        if email_change_undo.returned_to(locked, address, now=now):
            email_change_undo.tell(locked, previous, email_change_mail.RETURNED)
            security_alerts.email_moved(locked)
        elif previous:
            security_alerts.email_changed(locked, previous)
        else:  # no undo to offer, and the account just got a way in it did not have
            security_alerts.signin_method_linked(locked)
        if not previous:
            email_change_undo.tell(locked, left, email_change_mail.UNPROVEN)
    from apps.makerspaces.import_adoption import adopt_pending_memberships_for_user
    adopt_pending_memberships_for_user(locked)
    return address


def can_return(user, alert):
    """Whether using ``alert``'s undo link now would bring its address back: the check ``restore`` makes."""
    return is_person(user) and (_normalize_email(user.email) == alert.previous_email
                                or not _blocks(_holder(user, alert.previous_email), timezone.now()))


def restore(user, alert):
    """"This wasn't me" from the old address: bring it back on a locked account. True when it is back.

    If another account proved that address meanwhile, this one keeps no address at all: the address an
    intruder chose must never receive the reset code. ``security_not_me`` then mails the one-time sign-in link to
    the old address, which its reader has just proved.
    """
    if not alert.previous_email or not is_person(user):
        return False
    if _normalize_email(user.email) == alert.previous_email:
        return True
    # The only one told of the undo who did not ask for it; also the owner's warning if the old mailbox was stolen.
    email_change_undo.tell(user, user.email if user.email_verified_at else "", email_change_mail.UNDONE)
    restored = _take(user, alert.previous_email, timezone.now())
    if not restored:
        user.email = ""
        # The account did prove an address once. Without this it would count as an unconfirmed sign-up, which may
        # not even open the page where the person sets a new address.
        user.self_registered_at = None
        user.save(update_fields=["email", "self_registered_at"])
    if user.deletion_requested_at is not None:  # the sealed copy names whose records the purge clears
        from apps.makerspaces.secrets import encrypt_value

        user.deletion_email_ciphertext = encrypt_value(user.email) if user.email else ""
        user.save(update_fields=["deletion_email_ciphertext"])
    audit_events.record_auth_event(user, "auth.email_change_undone", target=user, meta={
        "restored": restored, "email_hash": audit_events.fingerprint(alert.previous_email)})
    security_alerts.email_moved(user)
    return restored

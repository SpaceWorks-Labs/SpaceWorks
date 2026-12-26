"""'This wasn't me': what one alert link does (#62; lane S-B).

The link is ``/security/not-me#token=<signing.dumps({"a": alert id, "n": nonce})>``: the
token sits in the URL FRAGMENT, so it never reaches a server log, a proxy or a Referer;
the page POSTs it to ``auth/security-alerts/not-me`` explicitly, cookie-less. Using it, in
one transaction:

- signs the account out everywhere (``revoke_all_credentials``: sessions, refresh tokens,
  device grants, pending proofs) and forgets every remembered device;
- unlinks every phone number and social sign-in (decision 2191: the person has just proved
  the e-mail address and can link them again), and removes authenticators, passkeys and
  recovery codes added since the earliest alert still unused (decision 2244), and calendar links and
  browser alerts (``account_access_kinds`` decides every kind);
- turns the password off (``set_unusable_password``) and requests a reset code to the
  account email through the ordinary recovery queue; where password sign-in is off and
  nothing else is left, e-mails a one-time sign-in link instead (``security_sign_in_link``); the same link
  goes to the old address when that one cannot come back, since the account then has no address (2307);
- ends the open staff invitations the person sent since then and tells the managers of their spaces, when the
  person has staff or organization authority;
- on an account waiting for deletion the reset request becomes a restore mail, never a one-time sign-in link; on
  an account linked to another one nothing changes and the answer says so;
- when the address was changed after this alert, or by the change the alert is about, first brings the old
  address back, so the code goes there (2263d, 2307; ``email_change_undo.undo_link``);
- marks this alert used and expires every other outstanding alert of the person, except the
  earlier ``email_changed`` ones (``expire_outstanding``).

Older second factors stay, so an e-mail intruder cannot use the link to strip two-step
sign-in: if the person also lost their authenticator, the answer names who the MFA-reset rule lets reset it. Any refusal is one generic
``security_alert_used`` (unknown, forged, expired or already used).
"""

import hmac
import logging
from datetime import timedelta
from django.utils.translation import gettext
from django.conf import settings
from django.core import signing
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts import security_not_me_left, security_not_me_links, security_sign_in_link
from apps.accounts.login_security_contract import SECURITY_ALERT_USED
from apps.accounts.security_not_me_methods import plan, remove_added_methods, summary
from apps.core.lock_order import enter_pii_fence

RESTORE_TIME = timedelta(hours=48)  # the restore mail works for 24 hours, and somebody may have to set an address first

logger = logging.getLogger(__name__)


class SecurityAlertUsed(ValidationError):
    def __init__(self):
        super().__init__({"detail": gettext("This link has already been used or has expired."), "code": SECURITY_ALERT_USED})


def _payload(token):
    from apps.accounts.security_alerts import TOKEN_SALT
    try:
        data = signing.loads(token, salt=TOKEN_SALT,
                             max_age=timedelta(days=settings.SECURITY_ALERT_LINK_TTL_DAYS))
    except (signing.BadSignature, TypeError, ValueError):
        raise SecurityAlertUsed() from None
    if not isinstance(data, dict) or not isinstance(data.get("a"), int) or not isinstance(data.get("n"), str):
        raise SecurityAlertUsed()
    return data["a"], data["n"]


def _spent(alert_id, nonce):
    """A used, unexpired alert whose token is right: what a second sign-in link may be asked with."""
    from apps.accounts.models import SecurityAlert
    from apps.accounts.security_alerts import nonce_digest
    row = SecurityAlert.objects.filter(pk=alert_id, used_at__isnull=False, expires_at__gt=timezone.now()).first()
    if row is None or not hmac.compare_digest(row.nonce_digest, nonce_digest(nonce)):
        raise SecurityAlertUsed()
    return row


def resend_link(token):
    """Mail the one-time sign-in link of a used alert again (decision 2244)."""
    from apps.accounts.email_change_undo import mailbox
    from apps.accounts.models import User

    row = _spent(*_payload(token))
    link_sent = []
    with transaction.atomic():
        user = User.objects.select_for_update().filter(pk=row.user_id).first()
        if user is None or not security_sign_in_link.renewable(user, row.pk):
            raise SecurityAlertUsed()
        raw = security_sign_in_link.replace(user, row.pk)
        transaction.on_commit(lambda: link_sent.append(security_sign_in_link.send(user, raw, to=mailbox(user, row))))
    # Asked after the send: a refused mail does not use up a link.
    return {"sign_in_link": "sent" if any(link_sent) else "failed",
            "can_resend": security_sign_in_link.renewable(user, row.pk)}


def _live(alert_id, nonce, *, lock=False):
    from apps.accounts.models import SecurityAlert
    from apps.accounts.security_alerts import nonce_digest
    rows = SecurityAlert.objects.select_for_update() if lock else SecurityAlert.objects
    row = rows.filter(pk=alert_id).first()
    if (row is None or row.used_at is not None or row.expires_at <= timezone.now()
            or not hmac.compare_digest(row.nonce_digest, nonce_digest(nonce))):
        raise SecurityAlertUsed()
    return row


def expire_outstanding(user, *, now=None, used=None):
    """Every unused alert of ``user`` stops working (an alert ``used``, a reset completed).

    Except a link that brings an old address back: only that link itself, or one sent to an address
    held even earlier, ends it here. Otherwise an intruder who moved the account to their own address could
    kill the owner's link by resetting the password there. ``email_change_undo`` holds the two other ways it
    ends: the account went back to that address, or a superadmin changed the address.
    """
    from django.db.models import Q
    from apps.accounts.models import SecurityAlert
    ends = Q(previous_email="")
    if used is not None and used.previous_email:
        ends |= Q(pk__gte=used.pk)
    return SecurityAlert.objects.filter(ends, user_id=user.pk, used_at__isnull=True).update(
        used_at=now or timezone.now())


def mfa_reset_contacts(user):
    """Who may reset this person's second factors under the MFA-reset rule."""
    from apps.accounts.mfa_reset import _authority_only_in
    from apps.accounts.rbac import is_space_manager_identity
    from apps.makerspaces.models import MakerspaceMembership
    spaces = []
    # Staff rows only: the rule (``mfa_reset.rule_for``) lets a Space Manager reset only
    # someone who staffs their space, so a community membership names nobody.
    memberships = (MakerspaceMembership.staff_tracks.filter(user=user, status="active")
                   .select_related("makerspace").order_by("makerspace__name"))
    for membership in memberships[:20]:
        space = membership.makerspace
        if any(item["slug"] == space.slug for item in spaces):
            continue
        if not is_space_manager_identity(user, space.pk) and _authority_only_in(user, space.pk):
            spaces.append({"name": space.name, "slug": space.slug})
    return {"superadmin": True, "space_managers_of": spaces}


def _way_back(user, found, returns, address, request):
    """``(sign-in link, reset mail)``: what goes to ``address`` once the link was used. Neither for a disabled account."""
    from apps.accounts.password_reset_context import recovery_origin, reset_allowed

    pending = user.deletion_requested_at is not None
    if not user.is_active and not pending:
        return False, False
    # A one-time link refuses an account waiting for deletion; the reset request restores it.
    if not pending and (returns is False or security_sign_in_link.needed(user, found)):
        return True, False
    user.email = address
    return False, reset_allowed(user, context=_context(user), origin=recovery_origin(request) if request else "")


def _context(user):
    return "platform" if user.is_superuser or user.role == type(user).Role.SUPERADMIN else "member"


def preview(token, request=None):
    """What using this link would remove. Reads only: nothing is revoked, spent or audited."""
    from apps.accounts.models import User

    alert_id, nonce = _payload(token)
    try:
        row = _live(alert_id, nonce)
    except SecurityAlertUsed:
        spent = _spent(alert_id, nonce)
        owner = User.objects.filter(pk=spent.user_id).first()
        if owner is None or not security_sign_in_link.renewable(owner, spent.pk):
            raise
        return {"preview": True, "resend_link": True}
    user = User.objects.filter(pk=row.user_id).first()
    if user is None:
        raise SecurityAlertUsed()
    if user.merged_into_id is not None:
        return {"preview": True, "linked_elsewhere": True}
    from apps.accounts import email_change, email_change_undo
    undo = email_change_undo.undo_link(row)
    found = plan(user, row, undo=undo)
    returns = email_change.can_return(user, undo) if undo else None
    address = "" if returns is False else undo.previous_email if returns else (user.email or "").strip()
    pending = user.deletion_requested_at is not None
    link, reset = _way_back(user, found, returns, address, request)
    return {"preview": True, "removed": summary(found),
            "sign_in_link": link, "email_restored": returns, "deletion_pending": pending,
            "password_reset_requested": reset}


def _keep_for_the_restore(user, now):
    """The purge never comes before the restore mail asked for now has run out."""
    user.deletion_purge_after = max(user.deletion_purge_after or now, now + RESTORE_TIME)
    user.save(update_fields=["deletion_purge_after"])


def _linked_elsewhere(user, row):
    """The account became part of another one: there is nothing left here to secure, and saying so would be wrong."""
    from apps.accounts import audit_events

    audit_events.record_auth_event(None, "auth.not_me_used", target=user,
                                   meta={"kind": row.kind, "linked_elsewhere": True})
    return {"signed_out": False, "closing_later": False, "staff_to_review": False,
            "email_restored": None, "password_reset_requested": False, "sign_in_link": None,
            "deletion_pending": False, "linked_elsewhere": True, "check_spaces": False,
            "removed": summary({"passkeys": [], "providers": []}),
            "mfa_reset": {"superadmin": True, "space_managers_of": []}}


def use(token, request):
    alert_id, nonce = _payload(token)
    row = _live(alert_id, nonce)  # cheap refusal before any lock
    from apps.accounts import audit_events, device_memory, email_change, email_change_undo
    from apps.accounts.authority_summary_notices import account_secured
    from apps.accounts.credential_revocation import revoke_all_credentials
    from apps.accounts.models import PasswordResetEnvelope, User
    from apps.accounts.services_password_reset import RESEND_COOLDOWN
    from apps.accounts.staff_identity import has_elevated_authority
    user = User.objects.filter(pk=row.user_id).first()
    if user is None:
        raise SecurityAlertUsed()
    if user.merged_into_id is not None:
        return _linked_elsewhere(user, row)
    with transaction.atomic():
        enter_pii_fence(())  # level 0: before any space row; the credential revocation asks for it again
        security_not_me_links.lock_first(user)
        # The shared credential lock order first (Tenant -> Invitations -> User -> ...).
        try:
            ended = revoke_all_credentials(user, reason="account.not_me", actor=user)
        except User.DoesNotExist as exc:
            raise SecurityAlertUsed() from exc
        row = _live(alert_id, nonce, lock=True)
        now = timezone.now()
        locked = User.objects.select_for_update().get(pk=row.user_id)
        if locked.merged_into_id is not None:  # a merge finished while this waited; the next try says so
            raise SecurityAlertUsed()
        pending = locked.deletion_requested_at is not None
        if pending:
            _keep_for_the_restore(locked, now)
        device_memory.revoke_all(locked, now=now)
        undo = email_change_undo.undo_link(row, lock=True)
        email_restored = email_change.restore(locked, undo) if undo else None
        found = remove_added_methods(locked, row, undo=undo)
        removed = {**summary(found), "browser_alerts": ended["browser_alerts"]}
        left = security_not_me_left.remaining(locked, found["since"])  # what a space refused
        entered = found.get("entered_since")  # roles are only listed to the signed-in owner, never removed here
        review = bool(entered and security_not_me_left.given(locked, entered))
        check_spaces = has_elevated_authority(locked) or locked.is_superuser
        if check_spaces:
            transaction.on_commit(lambda: account_secured(locked), robust=True)
        locked.set_unusable_password()
        locked.save(update_fields=["password"])
        expire_outstanding(locked, now=now, used=undo or row)
        audit_events.record_auth_event(locked, "auth.not_me_used", target=locked,
                                       meta={"kind": row.kind, "removed": removed, **({"left": left} if left else {}),
                                             **({"staff_since": entered.isoformat()} if review else {})})
        email = (locked.email or "").strip()
        platform = _context(locked) == "platform"
        link_needed, reset = _way_back(locked, found, email_restored, email, request)
        link_sent = []
        mailbox = email or (undo.previous_email if email_restored is False else "")
        if link_needed and mailbox:
            # A reset password would be refused here (or has no address to go to), so the link gets them back in.
            raw = security_sign_in_link.create(locked, row.pk)
            transaction.on_commit(lambda: link_sent.append(security_sign_in_link.send(locked, raw, to=mailbox)))
        elif reset:
            # Whoever asked for a code a moment ago must not keep the owner's own from leaving.
            PasswordResetEnvelope.objects.filter(user=locked).update(requested_at=now - RESEND_COOLDOWN)
            transaction.on_commit(lambda: _request_reset(email, platform, request))
    security_not_me_left.close(left)
    closing_later = any(security_not_me_left.is_open(item) for item in left)
    return {"signed_out": True, "email_restored": email_restored, "closing_later": closing_later,
            "staff_to_review": review,
            "password_reset_requested": reset, "removed": removed,
            "sign_in_link": ("sent" if any(link_sent) else "failed") if link_needed else None,
            "deletion_pending": pending, "linked_elsewhere": False, "check_spaces": check_spaces,
            "mfa_reset": mfa_reset_contacts(locked) if not platform else {"superadmin": True, "space_managers_of": []}}


def _request_reset(email, platform, request):
    if not email:
        return
    from apps.accounts.password_reset_context import recovery_origin
    from apps.accounts.services_password_reset import PasswordResetCooldown, request_password_reset
    try:
        request_password_reset(email, context="platform" if platform else "member", origin=recovery_origin(request))
    except PasswordResetCooldown:
        pass
    except Exception:
        logger.exception("not_me_reset_request_failed")

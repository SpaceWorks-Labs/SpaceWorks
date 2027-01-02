"""Which ways in "This wasn't me" removes (decisions 2191 and 2244).

Every phone number and social sign-in goes: the person has just proved the e-mail address
and can link them again. Second factors go only when added since the earliest alert of this
person that is still unused and unexpired, not only the one opened: an intruder who added a
passkey and then changed the password leaves two alerts, and using the newest one must not
keep the passkey. Older factors stay, so an e-mail intruder cannot strip two-step sign-in. When a changed
address comes back, alerts that were ended since that change count as well: a password reset at the new
address ends them. ``account_access_kinds`` lists every other kind and ``security_not_me_links`` ends the ones
that live outside the account.

``plan`` only reads, so the page can show the list before the person confirms.
"""

import uuid
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from apps.accounts import audit_events, security_not_me_links
from apps.accounts.login_security_contract import ALERT_EMAIL_CHANGED, ALERT_LOCKOUT, ALERT_MFA_CHANGED

# A two-step change is alerted right after it commits, so "at the event" reaches this far back.
SAME_EVENT = timedelta(minutes=1)


def _cut_off(rows):
    first = rows.order_by("sent_at", "pk").first()
    return first and (first.sent_at - SAME_EVENT if first.kind == ALERT_MFA_CHANGED else first.sent_at)


def _mailed(user_id):
    """The unexpired alerts, without the rows that never were a mail (``security_alerts.email_moved``)."""
    from apps.accounts.models import SecurityAlert

    return SecurityAlert.objects.filter(user_id=user_id, expires_at__gt=timezone.now()).exclude(
        kind=ALERT_EMAIL_CHANGED, previous_email="")


def open_since(user_id):
    """When the earliest event of an open alert began, or ``None`` when no alert is open."""
    return _cut_off(_mailed(user_id).filter(used_at__isnull=True))


def _since(alert, undo=None, *, entered=False):
    """When the earliest event the person has not dealt with began.

    ``undo`` is the undo link used with ``alert``: whoever changed the address may have ended the alerts
    sent before it, so an alert used since then was not the person's doing. ``entered``: only alerts that can mean
    somebody got in; a pause after wrong passwords cannot, so it dates nothing but links (``None`` if it is all).
    """
    open_then = Q(used_at__isnull=True)
    if undo is not None:
        open_then |= Q(used_at__gte=undo.sent_at)
    rows = _mailed(alert.user_id).filter(open_then)
    if entered:
        rows = rows.exclude(kind=ALERT_LOCKOUT)
        if alert.kind == ALERT_LOCKOUT:
            return _cut_off(rows)
    return _cut_off(rows) or (alert.sent_at - SAME_EVENT if alert.kind == ALERT_MFA_CHANGED else alert.sent_at)


def plan(user, alert, row=None, *, undo=None):
    """What using ``alert`` would remove. ``row`` is the person's ``UserMFA``, ``undo`` the undo link used with it."""
    from apps.accounts.models import UserMFA, WebAuthnCredential
    from apps.audit.models import AuditLog

    since, entered = _since(alert, undo), _since(alert, undo, entered=True)
    row = row or UserMFA.objects.filter(user=user).first()
    added = WebAuthnCredential.objects.filter(user=user)
    passkeys = list(added.filter(created_at__gte=entered)) if entered else []
    kept_passkeys = (added.filter(created_at__lt=entered) if entered else added).exists()
    authenticator = bool(entered and row and row.enabled_at and row.enabled_at >= entered)
    codes = False
    if entered and row and row.recovery_digests:
        regenerated = AuditLog.objects.filter(
            actor=user, action="auth.mfa_recovery_regenerated", created_at__gte=entered).exists()
        no_factor_left = bool(passkeys) and not kept_passkeys and not (row.enabled_at and not authenticator)
        codes = authenticator or regenerated or no_factor_left
    return {"phone": bool(user.phone_e164),
            "providers": sorted(user.social_identities.values_list("provider", flat=True)),
            "authenticator": authenticator, "passkeys": passkeys, "kept_passkeys": kept_passkeys,
            "recovery_codes": codes, "since": since, "entered_since": entered, **security_not_me_links.count(user, since)}


def summary(found):
    """The answer's ``removed`` object."""
    return {"phone": bool(found.get("phone")), "providers": found["providers"],
            **{key: found.get(key, False) for key in ("authenticator", "recovery_codes")},
            **{key: found.get(key, 0) for key in ("calendar_links", "older_calendar_links", "browser_alerts",
                                                  "staff_invitations")},
            "passkeys": len(found["passkeys"])}


def remove_added_methods(user, alert, *, undo=None):
    """Unlink and remove for a locked ``user``, inside the caller's transaction; return the plan."""
    from apps.accounts.models import UserMFA

    row = UserMFA.objects.select_for_update().filter(user=user).first()
    found = plan(user, alert, row, undo=undo)
    found.update(security_not_me_links.end(user, found["since"]))
    if found["phone"]:
        audit_events.record_auth_event(user, "member.phone_unlinked", target=user,
                                       meta={"phone_hash": audit_events.fingerprint(user.phone_e164)})
        user.phone_e164, user.phone_verified_at = "", None
        user.save(update_fields=["phone_e164", "phone_verified_at"])
    for identity in user.social_identities.select_for_update().order_by("provider"):
        audit_events.record_auth_event(user, "auth.social_identity_unlinked", target=user,
                                       meta={"provider": identity.provider})
        identity.delete()
    for passkey in found["passkeys"]:
        audit_events.record_auth_event(user, "auth.passkey_removed", target=user, meta={"passkey_id": passkey.pk})
        passkey.delete()
    if found["authenticator"]:
        row.secret, row.enabled_at, row.last_step = "", None, -1
        audit_events.record_auth_event(user, "auth.mfa_disabled", target=user)
    if found["recovery_codes"]:
        row.recovery_digests = []
    if row and (found["authenticator"] or found["passkeys"] or found["recovery_codes"]):
        row.version = uuid.uuid4()
        row.save(update_fields=["secret", "enabled_at", "last_step", "recovery_digests", "version"])
    return found

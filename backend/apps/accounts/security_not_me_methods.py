"""Which ways in "This wasn't me" removes (decisions 2191 and 2244).

Every phone number and social sign-in goes: the person has just proved the e-mail address
and can link them again. Second factors go only when added since the earliest alert of this
person that is still unused and unexpired, not only the one opened: an intruder who added a
passkey and then changed the password leaves two alerts, and using the newest one must not
keep the passkey. Older factors stay, so an e-mail intruder cannot strip two-step sign-in.

``plan`` only reads, so the page can show the list before the person confirms.
"""

import uuid
from datetime import timedelta

from django.utils import timezone

from apps.accounts import audit_events
from apps.accounts.login_security_contract import ALERT_MFA_CHANGED

# A two-step change is alerted right after it commits, so "at the event" reaches this far back.
SAME_EVENT = timedelta(minutes=1)


def _since(alert):
    """When the earliest event the person has not dealt with began."""
    from apps.accounts.models import SecurityAlert

    first = (SecurityAlert.objects.filter(
        user_id=alert.user_id, used_at__isnull=True, expires_at__gt=timezone.now(),
    ).order_by("sent_at", "pk").first()) or alert
    return first.sent_at - SAME_EVENT if first.kind == ALERT_MFA_CHANGED else first.sent_at


def plan(user, alert, row=None):
    """What using ``alert`` would remove; ``row`` is the person's ``UserMFA``, if they have one."""
    from apps.accounts.models import UserMFA, WebAuthnCredential
    from apps.audit.models import AuditLog

    since = _since(alert)
    row = row or UserMFA.objects.filter(user=user).first()
    passkeys = list(WebAuthnCredential.objects.filter(user=user, created_at__gte=since))
    kept_passkeys = WebAuthnCredential.objects.filter(user=user, created_at__lt=since).exists()
    authenticator = bool(row and row.enabled_at and row.enabled_at >= since)
    codes = False
    if row and row.recovery_digests:
        regenerated = AuditLog.objects.filter(
            actor=user, action="auth.mfa_recovery_regenerated", created_at__gte=since).exists()
        no_factor_left = bool(passkeys) and not kept_passkeys and not (row.enabled_at and not authenticator)
        codes = authenticator or regenerated or no_factor_left
    return {"phone": bool(user.phone_e164),
            "providers": sorted(user.social_identities.values_list("provider", flat=True)),
            "authenticator": authenticator, "passkeys": passkeys, "kept_passkeys": kept_passkeys,
            "recovery_codes": codes}


def summary(found):
    """The answer's ``removed`` object."""
    return {**{key: found[key] for key in ("phone", "providers", "authenticator", "recovery_codes")},
            "passkeys": len(found["passkeys"])}


def remove_added_methods(user, alert):
    """Unlink and remove for a locked ``user``, inside the caller's transaction; return the plan."""
    from apps.accounts.models import UserMFA

    row = UserMFA.objects.select_for_update().filter(user=user).first()
    found = plan(user, alert, row)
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

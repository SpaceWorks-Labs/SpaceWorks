"""Which ways in "This wasn't me" removes (decision 2191).

Every phone number and social sign-in goes: the person has just proved the e-mail address
and can link them again. Second factors go only when added at or after the reported event,
so an e-mail intruder cannot use the link to strip two-step sign-in.
"""

import uuid
from datetime import timedelta

from apps.accounts import audit_events
from apps.accounts.login_security_contract import ALERT_MFA_CHANGED

# A two-step change is alerted right after it commits, so "at the event" reaches this far back.
SAME_EVENT = timedelta(minutes=1)


def _since(alert):
    """When the reported event began: the alert, or a two-step change alerted just before it."""
    from apps.accounts.models import SecurityAlert

    change = (SecurityAlert.objects.filter(
        user_id=alert.user_id, kind=ALERT_MFA_CHANGED,
        sent_at__gte=alert.sent_at - SAME_EVENT, sent_at__lte=alert.sent_at,
    ).order_by("sent_at").first())
    return alert.sent_at if change is None else change.sent_at - SAME_EVENT


def remove_added_methods(user, alert):
    """Unlink and remove for a locked ``user``, inside the caller's transaction; return what went."""
    from apps.accounts.models import UserMFA, WebAuthnCredential
    from apps.audit.models import AuditLog

    since = _since(alert)
    removed = {"phone": False, "providers": [], "authenticator": False, "passkeys": 0, "recovery_codes": False}
    if user.phone_e164:
        audit_events.record_auth_event(user, "member.phone_unlinked", target=user,
                                       meta={"phone_hash": audit_events.fingerprint(user.phone_e164)})
        user.phone_e164, user.phone_verified_at = "", None
        user.save(update_fields=["phone_e164", "phone_verified_at"])
        removed["phone"] = True
    for identity in user.social_identities.select_for_update().order_by("provider"):
        removed["providers"].append(identity.provider)
        audit_events.record_auth_event(user, "auth.social_identity_unlinked", target=user,
                                       meta={"provider": identity.provider})
        identity.delete()

    row = UserMFA.objects.select_for_update().filter(user=user).first()
    for passkey in WebAuthnCredential.objects.filter(user=user, created_at__gte=since):
        audit_events.record_auth_event(user, "auth.passkey_removed", target=user, meta={"passkey_id": passkey.pk})
        passkey.delete()
        removed["passkeys"] += 1
    if row is None:
        return removed
    if row.enabled_at and row.enabled_at >= since:
        row.secret, row.enabled_at, row.last_step = "", None, -1
        removed["authenticator"] = True
        audit_events.record_auth_event(user, "auth.mfa_disabled", target=user)
    regenerated = AuditLog.objects.filter(
        actor=user, action="auth.mfa_recovery_regenerated", created_at__gte=since).exists()
    no_factor_left = (bool(removed["passkeys"]) and not row.enabled_at
                      and not WebAuthnCredential.objects.filter(user=user).exists())
    if row.recovery_digests and (removed["authenticator"] or regenerated or no_factor_left):
        row.recovery_digests = []
        removed["recovery_codes"] = True
    if removed["authenticator"] or removed["passkeys"] or removed["recovery_codes"]:
        row.version = uuid.uuid4()
        row.save(update_fields=["secret", "enabled_at", "last_step", "recovery_digests", "version"])
    return removed

"""A lasting cap on wrong second-factor codes (NIST 800-63B: at most 100 in a row).

``UserMFA.failed_attempts`` counts consecutive wrong codes across challenges and any
correct factor resets it. At the limit authenticator codes are refused for ``HOLD`` and
the lockout alert is sent; recovery codes and passkeys (not guessable) keep working, so
nobody is locked out for good. The count stays at the limit, so each later wrong code
starts a new hold. Callers hold the ``UserMFA`` row lock and commit a refusal.
"""

from datetime import timedelta

from django.utils import timezone

from apps.accounts import audit_events

FAILURE_LIMIT = 100
HOLD = timedelta(hours=24)


def held(row):
    return row.held_until is not None and row.held_until > timezone.now()


def counted(row, valid):
    """Record one answered code and return ``valid``. Refusals during a hold do not extend it."""
    if valid:
        if row.failed_attempts or row.held_until:
            row.failed_attempts, row.held_until = 0, None
            row.save(update_fields=["failed_attempts", "held_until"])
        return valid
    if held(row):
        return valid
    row.failed_attempts = min(row.failed_attempts + 1, FAILURE_LIMIT)
    if row.failed_attempts >= FAILURE_LIMIT:
        row.held_until = timezone.now() + HOLD
        audit_events.record_auth_event(row.user, "auth.mfa_failed", target=row.user,
                                       meta={"held_until": row.held_until.isoformat()})
        from apps.accounts.security_alerts import account_locked
        account_locked(row.user)
    row.save(update_fields=["failed_attempts", "held_until"])
    return valid

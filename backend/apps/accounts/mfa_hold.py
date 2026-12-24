"""A lasting cap on wrong second-factor codes (NIST 800-63B: at most 100 in a row).

``UserMFA.failed_attempts`` counts consecutive wrong codes across challenges and any
correct factor resets it. At the limit authenticator codes are refused for ``HOLD`` and
the lockout alert is sent; recovery codes and passkeys (not guessable) keep working, so
nobody is locked out for good. After a hold has run out the count goes on from
``RESUME``: one mistyped code does not start another, ten more do. Callers hold the ``UserMFA`` row lock and commit a refusal.
"""

from datetime import timedelta

from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext
from rest_framework.exceptions import AuthenticationFailed

from apps.accounts import audit_events

FAILURE_LIMIT = 100
HOLD = timedelta(hours=24)
RESUME = FAILURE_LIMIT - 10  # decision 2244: about ten guesses a day, each new hold alerting the owner


def held(row):
    return row.held_until is not None and row.held_until > timezone.now()


def refusal(row, factor, code):
    """The typed ``mfa_held`` refusal for an authenticator code answered during a hold, else None.

    Only for callers that already hold a proven first factor. The answer is the same whether or
    not the code was right, so it cannot be used to test codes."""
    from apps.accounts.login_security_contract import FACTOR_TOTP
    from apps.accounts.mfa_crypto import is_recovery_code

    if factor not in (None, FACTOR_TOTP) or not code or is_recovery_code(code) or not held(row):
        return None
    until = date_format(timezone.localtime(row.held_until), "j M Y, H:i e")
    return AuthenticationFailed({
        "detail": gettext("Authenticator codes are paused until %(until)s after too many wrong codes. "
                          "Use a recovery code or a passkey instead. If those attempts were not yours, "
                          "change your password.") % {"until": until},
        "code": "mfa_held", "held_until": row.held_until.isoformat()})


def counted(row, valid):
    """Record one answered code and return ``valid``. Refusals during a hold do not extend it."""
    if valid:
        if row.failed_attempts or row.held_until:
            row.failed_attempts, row.held_until = 0, None
            row.save(update_fields=["failed_attempts", "held_until"])
        return valid
    if held(row):
        return valid
    if row.held_until:  # a hold that ran out
        row.failed_attempts, row.held_until = min(row.failed_attempts, RESUME), None
    row.failed_attempts = min(row.failed_attempts + 1, FAILURE_LIMIT)
    if row.failed_attempts >= FAILURE_LIMIT:
        row.held_until = timezone.now() + HOLD
        audit_events.record_auth_event(row.user, "auth.mfa_failed", target=row.user,
                                       meta={"held_until": row.held_until.isoformat()})
        from apps.accounts.security_alerts import account_locked
        account_locked(row.user, hold=True)
    row.save(update_fields=["failed_attempts", "held_until"])
    return valid

"""Emailed sign-in codes for the unusual-login check, on S0's ``login_codes`` primitives.

The code lives only as a digest inside its ``MFAChallenge.context``: ``purpose`` (``risk``),
``code_digest`` (HMAC bound to the purpose and the challenge id), ``sent_at`` and
``resends``. A code lasts ``LOGIN_CODE_TTL_SECONDS`` (10 minutes), shares the challenge's
``MFA_MAX_ATTEMPTS`` and may be resent at most twice; each resend replaces the code. The
mail is platform mail (``stream=account``, never persisted) sent after commit.
"""

import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.translation import gettext
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied, ValidationError

from apps.accounts import audit_events, login_codes
from apps.accounts.login_security_contract import LOGIN_CODE_INVALID, PURPOSE_RISK

logger = logging.getLogger(__name__)
MAX_RESENDS = 2
# Codes mailed for NEW sign-ins, per account and hour (resends are capped per challenge).
CODES_PER_HOUR = 10
# Consecutive wrong codes across sign-ins at which the owner is told (and again every so many).
# Kept apart from the authenticator count (``UserMFA.failed_attempts``).
ALERT_AFTER = 20


class LoginCodeRefused(ValidationError):
    def __init__(self, detail="This code can no longer be sent. Start signing in again."):
        super().__init__({"detail": detail, "code": LOGIN_CODE_INVALID})


def assert_mail_budget(user):
    """Past the hourly limit the sign-in is refused; the check itself is never skipped.
    The caller holds the ``User`` row lock, so parallel sign-ins cannot pass together."""
    from apps.accounts.models_mfa import MFAChallenge

    from apps.accounts.password_reset_crypto import credential_fingerprint

    # Codes asked for with an old password do not count: a reset lifts the limit, as the answer says.
    recent = MFAChallenge.objects.filter(user=user, context__purpose=PURPOSE_RISK,
                                         credential_fingerprint=credential_fingerprint(user, user.email),
                                         created_at__gte=timezone.now() - timedelta(hours=1))
    if recent.count() >= CODES_PER_HOUR:
        logger.warning("login_code_limit_reached", extra={"user_id": user.pk})
        raise AuthenticationFailed({
            "detail": gettext("Too many sign-in codes were sent for this account. Wait an hour, "
                              "or reset your password."),
            "code": "login_code_limit"})


def note_wrong_code(user):
    """Tell the owner when wrong codes keep coming; counted since the last completed sign-in."""
    from apps.accounts import security_alerts
    from apps.audit.models import AuditLog

    ours = AuditLog.objects.filter(actor=user)
    since = ours.filter(action="auth.mfa_verified").order_by("-created_at").values_list("created_at", flat=True).first()
    wrong = ours.filter(action="auth.login_code_failed")
    count = (wrong.filter(created_at__gt=since) if since else wrong).count()
    if count and count % ALERT_AFTER == 0:
        security_alerts.account_locked(user)


def _subject(challenge):
    return f"mfa-challenge:{challenge.pk}"


def issue(challenge, *, resend=False):
    """Store a fresh code on ``challenge`` (caller saves nothing else) and mail it after
    commit. ``resend`` counts against the two allowed resends."""
    code = login_codes.new_code()
    now = timezone.now()
    context = dict(challenge.context or {})
    context.update(purpose=PURPOSE_RISK, code_digest=login_codes.digest(code, PURPOSE_RISK, _subject(challenge)),
                   sent_at=now.isoformat(), resends=int(context.get("resends", 0)) + (1 if resend else 0))
    challenge.context = context
    challenge.expires_at = login_codes.expires_at(now)
    challenge.save(update_fields=["context", "expires_at"])
    user_id = challenge.user_id
    transaction.on_commit(lambda: _send(user_id, code))
    audit_events.record_auth_event(challenge.user, "auth.login_code_sent", target=challenge.user,
                                   meta={"resend": resend})


def verify(challenge, code):
    """True when ``code`` is this challenge's current, unexpired code."""
    context = challenge.context or {}
    sent = parse_datetime(context.get("sent_at") or "")
    if context.get("purpose") != PURPOSE_RISK or sent is None:
        return False
    if login_codes.is_expired(login_codes.expires_at(sent)):
        return False
    return login_codes.verify(context.get("code_digest"), code, PURPOSE_RISK, _subject(challenge))


@transaction.atomic
def resend(raw, request):
    """Resend the code of one live risk challenge (POST ``auth/login-code/resend``)."""
    from apps.accounts.mfa_challenges import _locked
    from apps.accounts.models import User, UserMFA

    try:
        challenge, _, _ = _locked(raw, request)
    except (AuthenticationFailed, PermissionDenied, User.DoesNotExist, UserMFA.DoesNotExist) as exc:
        raise LoginCodeRefused() from exc
    if (challenge.context.get("purpose") != PURPOSE_RISK
            or int(challenge.context.get("resends", 0)) >= MAX_RESENDS):
        raise LoginCodeRefused()
    issue(challenge, resend=True)
    return {"sent": True, "expires_in": settings.LOGIN_CODE_TTL_SECONDS,
            "resends_left": MAX_RESENDS - int(challenge.context["resends"])}


def _send(user_id, code):
    from apps.accounts import security_alerts
    try:
        security_alerts.send_login_code(user_id, code)
    except Exception:
        logger.exception("login_code_send_failed")

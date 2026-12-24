"""Which account a sign-in request is for, read from its body before any credential is checked.

The per-account counters and the remembered-device bypass need the same answer whatever spelling the person
typed (username, email or phone), and also at the second step, which carries only its challenge. The ROUTE says
which field that is: any other name in the body is ignored, because the route ignores it too (aud-security R2).
"""

import json
import logging

logger = logging.getLogger(__name__)
_BODY_LIMIT = 16 * 1024
#: Route name -> the field the route itself reads. A guarded route that is not listed names no account, so it gets
#: no remembered-device bypass (passkey, provider, claim-code and signed-in routes).
FIELD_BY_ROUTE = {
    "auth-login": "username", "device-login": "username", "admin:login": "username",
    "auth-account-restore-social-start": "username",
    "auth-member-sign-up": "email", "auth-forgot-password": "email", "auth-reset-password": "email",
    "auth-account-restore-email": "email",
    "auth-phone-login-start": "phone", "auth-phone-login-confirm": "phone", "auth-account-restore-phone": "phone",
    "auth-mfa-enroll": "challenge", "auth-mfa-verify": "challenge", "auth-mfa-confirm": "challenge",
    "auth-mfa-passkey-options": "challenge", "auth-login-code-resend": "challenge",
    "auth-account-merge-start": "identifier",
}


def body(request):
    """The small JSON object (or the form) a sign-in request posts, else ``{}``."""
    if request.content_type != "application/json":
        return request.POST if request.method == "POST" else {}
    try:
        if int(request.META.get("CONTENT_LENGTH") or 0) > _BODY_LIMIT:
            return {}
        payload = json.loads(request.body or b"{}")
    except (ValueError, TypeError, RecursionError):
        return {}
    return payload if isinstance(payload, dict) else {}


def field_for(request):
    """The one body field this route signs in with, or ``""`` when its body names no account."""
    return FIELD_BY_ROUTE.get(getattr(getattr(request, "resolver_match", None), "view_name", None), "")


def identifier_in(payload, request):
    """The account name this route reads from its body, exactly as typed, or ``""``."""
    field = field_for(request)
    value = payload.get(field) if field and field != "challenge" else None
    return value if isinstance(value, str) else ""


def account_for(payload, request):
    """The one account this route would work on for this body, or None. Never raises into the door that asked."""
    field = field_for(request)
    value = payload.get(field) if field else None
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return _LOOKUPS[field](value.strip(), payload, request) if field in _LOOKUPS else None
    except Exception:
        logger.warning("sign_in_target_unreadable", exc_info=True)
        return None


def _by_username(value, payload, request):
    from apps.accounts.login_context import resolve_identifier

    return resolve_identifier(value, request)


def _by_email(value, payload, request):
    from apps.accounts.password_reset_context import resolve_account

    platform = _reads_context(request) and payload.get("context") == "platform"
    return resolve_account(value, context="platform" if platform else "member")


def _reads_context(request):
    return request.resolver_match.view_name in ("auth-forgot-password", "auth-reset-password")


def _by_phone(value, payload, request):
    from apps.accounts.models import User
    from apps.accounts.phone_numbers import normalize_or_none

    phone = normalize_or_none(value)
    return User.objects.filter(phone_e164=phone, phone_verified_at__isnull=False).first() if phone else None


def _by_challenge(value, payload, request):
    from apps.accounts.mfa_challenges import digest
    from apps.accounts.models_mfa import MFAChallenge

    row = MFAChallenge.objects.filter(token_digest=digest(value)).select_related("user").first() if len(value) <= 200 else None
    return row.user if row is not None else None


#: ``identifier`` (account linking) is missing on purpose: the target there is another account, whose device this is not.
_LOOKUPS = {"username": _by_username, "email": _by_email, "phone": _by_phone, "challenge": _by_challenge}


def counted_name(payload, request):
    """The name failures are counted under: the account's username, else what was typed."""
    user = account_for(payload, request)
    return user.username if user is not None else identifier_in(payload, request)

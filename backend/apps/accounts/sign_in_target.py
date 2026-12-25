"""Which account a sign-in request is for, read from its body before any credential is checked.

The per-account counters and the remembered-device bypass need the same answer whatever spelling the person
typed (username, email or phone), and also at the second step, which carries only its challenge. The ROUTE says
which field that is: any other name in the body is ignored, because the route ignores it too (aud-security R2).

The limits must read what the route reads, so the body goes through the same parser and a number becomes text as in
``CharField``. What this module cannot read is refused on a route that names an account (``refusal``) and never
counts as "names nobody" (aud-security r3 R1).
"""

import io
import logging

from django.conf import settings
from rest_framework.exceptions import ParseError
from rest_framework.parsers import JSONParser

logger = logging.getLogger(__name__)
_BODY_LIMIT = 16 * 1024
_PROOF_BODY_LIMIT = 128 * 1024
#: Routes where a phone app sends its attestation proof along: up to 64 KB of text by the documented contract.
PROOF_ROUTES = frozenset({"device-login", "auth-phone-login-confirm", "auth-account-restore-phone"})
_FORMS = frozenset({"application/x-www-form-urlencoded", "multipart/form-data"})
CONTROL_LOGIN = "admin:login"  # a Django page: it reads the form and never JSON
TOO_LARGE, UNSUPPORTED = 413, 415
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


def _route(request):
    return getattr(getattr(request, "resolver_match", None), "view_name", None)


def _length(request):
    try:
        return int(request.META.get("CONTENT_LENGTH") or 0)
    except ValueError:
        return 0


def _too_large(request):
    return _length(request) > (_PROOF_BODY_LIMIT if _route(request) in PROOF_ROUTES else _BODY_LIMIT)


def refusal(request):
    """``TOO_LARGE`` or ``UNSUPPORTED`` when this route names an account but its body cannot be read here, else None."""
    if not field_for(request) or not _length(request) or request.content_type in _FORMS:
        return None
    if request.content_type != "application/json":
        return UNSUPPORTED
    return TOO_LARGE if _too_large(request) else None


def body(request):
    """The JSON object (or the form) a sign-in request posts, as the route's own parser reads it, else ``{}``."""
    if request.content_type != "application/json" or _route(request) == CONTROL_LOGIN:
        return request.POST if request.method == "POST" else {}
    if not _length(request) or _too_large(request):
        return {}
    try:
        payload = JSONParser().parse(
            io.BytesIO(request.body), parser_context={"encoding": request.encoding or settings.DEFAULT_CHARSET})
    except (ParseError, ValueError, TypeError, RecursionError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _text(value):
    """The text ``CharField`` makes of a posted value: numbers count, true/false, lists and objects do not."""
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return ""
    return str(value)


def impossible(name):
    """True for text no account can be named: a NUL, or half of a surrogate pair. The route answers 400 to it."""
    return any(letter == "\0" or "\ud800" <= letter <= "\udfff" for letter in name)


def field_for(request):
    """The one body field this route signs in with, or ``""`` when its body names no account."""
    return FIELD_BY_ROUTE.get(_route(request), "")


def identifier_in(payload, request):
    """The account name this route reads from its body, exactly as typed, or ``""``."""
    field = field_for(request)
    return _text(payload.get(field)) if field and field != "challenge" else ""


def account_for(payload, request):
    """The one account this route would work on for this body, or None. Never raises into the door that asked."""
    field = field_for(request)
    value = _text(payload.get(field)) if field else ""
    if not value.strip() or impossible(value):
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

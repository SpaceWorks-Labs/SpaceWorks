"""Which account a sign-in request is for, read from its body before any credential is checked.

The per-account counters and the remembered-device bypass need the same answer whatever spelling the person
typed (username, email or phone), and also at the second step, which carries only its challenge.
"""

import json
import logging

logger = logging.getLogger(__name__)
_BODY_LIMIT = 16 * 1024
_IDENTIFIER_FIELDS = ("username", "email", "identifier", "phone")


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


def identifier_in(payload):
    """The account name a body carries, exactly as typed, or ``""``."""
    return next((str(payload[name]) for name in _IDENTIFIER_FIELDS if isinstance(payload.get(name), str)), "")


def account_for(payload, request):
    """The one account this body signs in to, or None. Never raises into the door that asked."""
    from apps.accounts.login_context import resolve_identifier
    from apps.accounts.models import User
    from apps.accounts.models_mfa import MFAChallenge
    from apps.accounts.mfa_challenges import digest
    from apps.accounts.phone_numbers import normalize_or_none

    try:
        name = identifier_in(payload).strip()
        if name:
            user = resolve_identifier(name, request)
            phone = None if user is not None or not isinstance(payload.get("phone"), str) else normalize_or_none(name)
            return User.objects.filter(phone_e164=phone, phone_verified_at__isnull=False).first() if phone else user
        challenge = payload.get("challenge")
        if isinstance(challenge, str) and 0 < len(challenge) <= 200:
            row = MFAChallenge.objects.filter(token_digest=digest(challenge)).select_related("user").first()
            return row.user if row is not None else None
    except Exception:
        logger.warning("sign_in_target_unreadable", exc_info=True)
    return None


def counted_name(payload, request):
    """The name failures are counted under: the account's username, else what was typed."""
    user = account_for(payload, request)
    return user.username if user is not None else identifier_in(payload)

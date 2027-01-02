"""One rule for every place a password or a code can be guessed (aud-security P2-F3, P2-F4, P2-F5, P2-F7).

Wrong guesses are counted for an hour, per account and per client network (an IPv6 client is its /64). The
counters listen to the same two signals as the IP guard: ``user_login_failed`` and ``login_refused``.

- ``session``: a signed-in person confirming their own password or code (step-up, password change, MFA settings).
- ``door``: a password sign-in that names an account. Its cap is high, because anyone can name anyone, and the
  person's own remembered device skips it, so nobody can lock a person out of the browser they already use.
- ``merge``: another account's password or code guessed while linking accounts.

The VIEW says which of the three it is (``guess_kind``); an access token sent along to a door changes nothing
(aud-security R1). The network count slows down only unknown sign-ins (decision 2275): doors and account linking,
never a signed-in person's own step-up, a network under an ALLOW rule, the named account's own remembered device, or
a request that solved the CAPTCHA, which is asked first wherever it is set up.

A cache outage counts nothing and blocks nothing, like the rest of the sign-in counters.
"""

import logging

from django.core.cache import cache
from rest_framework.throttling import BaseThrottle

from apps.accounts import ip_guard, sign_in_target

logger = logging.getLogger(__name__)
WINDOW_SECONDS = 3600
SESSION, DOOR, MERGE = "session", "door", "merge"
ACCOUNT_LIMITS = {SESSION: 20, DOOR: 100, MERGE: 5}
NETWORK_LIMIT = 300
CAPTCHA_SOLVED = "_secret_guess_captcha_solved"
#: ``login_refused`` reasons that are not a sign-in; every other failure counts at the door.
STEP_UP_FAILED, MERGE_PROOF_FAILED = "step_up_failed", "merge_proof_failed"
_REASONS = {STEP_UP_FAILED: SESSION, MERGE_PROOF_FAILED: MERGE}


def _account_key(kind, identifier):
    account = ip_guard.account_key(identifier)
    return f"sec:guess:{kind}:{account}" if account else ""


def _network_key(request):
    source = ip_guard.client_source(request)
    return f"sec:guess:net:{source.key}" if source.countable and source.key else ""


def record(request, identifier, kind):
    try:
        for key in (_account_key(kind, identifier), _network_key(request) if request is not None else ""):
            if key:
                ip_guard._incr(key, WINDOW_SECONDS)
    except Exception:  # cache outage: fail open
        logger.warning("secret_guess_cache_unavailable", exc_info=True)


def exhausted(kind, identifier):
    """True when this account took its hourly share of wrong guesses at this kind of route."""
    key = _account_key(kind, identifier)
    return bool(key) and ip_guard._read(key) >= ACCOUNT_LIMITS[kind]


def network_spent(request):
    """True when this client network took its hourly share of wrong guesses and no ALLOW rule covers it."""
    from apps.accounts import ip_rules
    from apps.accounts.login_security_contract import IP_ALLOW

    key = _network_key(request)
    if not key or ip_guard._read(key) < NETWORK_LIMIT:
        return False
    return ip_rules.decision(ip_guard.client_source(request).address)[0] != IP_ALLOW


def solved_captcha(request):
    """The CAPTCHA was solved for this very request (``LoginIPGuardMiddleware``)."""
    return bool(getattr(getattr(request, "_request", request), CAPTCHA_SOLVED, False))


def step_up_failed(request, user):
    """A signed-in person got their own password or code wrong."""
    from apps.accounts.security_signals import send_login_refused

    send_login_refused(request, user, STEP_UP_FAILED)


def _on_login_failed(sender, credentials=None, request=None, **kwargs):
    credentials = credentials if isinstance(credentials, dict) else {}
    identifier = credentials.get("username") or credentials.get("email") or ""
    record(request, identifier if isinstance(identifier, str) else "", DOOR)


def _on_login_refused(sender, request=None, user_hint=None, reason=None, **kwargs):
    identifier = user_hint if isinstance(user_hint, str) else getattr(user_hint, "username", "")
    record(request, identifier or "", _REASONS.get(reason, DOOR))


def connect_signals():
    from django.contrib.auth.signals import user_login_failed

    from apps.accounts.security_signals import login_refused

    user_login_failed.connect(_on_login_failed, dispatch_uid="accounts.secret_guess.login_failed")
    login_refused.connect(_on_login_refused, dispatch_uid="accounts.secret_guess.login_refused")


class SecretGuessThrottle(BaseThrottle):
    """Refuses before the secret is looked at once the account's or the network's hourly share is spent."""

    def allow_request(self, request, view):
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return True
        user = request.user
        kind = getattr(view, "guess_kind", SESSION)
        if kind == DOOR or not getattr(user, "is_authenticated", False):
            return self._door(request)
        if exhausted(SESSION, getattr(user, "username", "")):
            return False
        return kind != MERGE or not network_spent(request) or solved_captcha(request)

    @staticmethod
    def _door(request):
        data = request.data if hasattr(request.data, "get") else {}
        account = sign_in_target.account_for(data, request)
        named = account.username if account is not None else sign_in_target.identifier_in(data, request)
        refused = exhausted(DOOR, named) or (network_spent(request) and not solved_captcha(request))
        if not refused and sign_in_target.impossible(named):
            record(request, named, DOOR)  # the route refuses it before anything is guessed, so nobody else counts it
        return not refused or ip_guard.remembered_for(request, account)

    def wait(self):
        return WINDOW_SECONDS

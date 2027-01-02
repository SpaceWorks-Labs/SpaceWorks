"""``LoginIPGuardMiddleware``: platform IP rules, automatic blocks and Turnstile at the doors.

It acts only on sign-in-family views (a view class with ``login_ip_guard = True``, plus
``GUARDED_ROUTES`` for views this lane may not edit and the ``/control/`` login page), and
never on OPTIONS. Order of decisions for one request:

1. an ALLOW rule covering the client: no IP refusal at all;
2. a DENY rule: 429 ``ip_blocked`` (``Retry-After`` when the rule expires);
   then a body whose account cannot be read here: 413 or 415, before anything is counted (aud-security r3 R1);
3. an automatic block, unless the named account's own remembered device bypasses it: on a CAPTCHA route where
   Turnstile is active, a valid token lets it through (``captcha_required`` /
   ``captcha_failed`` otherwise); elsewhere 429 ``ip_blocked`` with ``Retry-After``;
4. Turnstile's own rule on CAPTCHA routes (after failures, a space's ``always``, or a network that spent its
   hourly wrong guesses: the CAPTCHA is asked before ``SecretGuessThrottle`` refuses; decision 2275);
   after many refused tokens 429 ``ip_blocked`` with ``Retry-After`` (``captcha_refusals``).

It sits before ``AxesMiddleware`` so a refused request never reaches a credential check.
"""

from django.utils.translation import gettext
import logging

from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse, JsonResponse
from django.utils import timezone

from apps.accounts import captcha_refusals, ip_guard, ip_rules, secret_guess, sign_in_target, turnstile
from apps.accounts.login_security_contract import CAPTCHA_FAILED, CAPTCHA_REQUIRED, IP_ALLOW, IP_BLOCKED, IP_DENY

logger = logging.getLogger(__name__)
ADMIN_LOGIN = "admin:login"
# Sign-in routes whose views belong to lanes that must not be edited here (passkeys: S-A).
GUARDED_ROUTES = frozenset({
    ADMIN_LOGIN, "auth-passkeys-authenticate-options", "auth-passkeys-authenticate-verify",
    "auth-mfa-passkey-options",
})
_UNSAFE = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def guarded(view_func, route):
    cls = getattr(view_func, "cls", None) or getattr(view_func, "view_class", None)
    return bool(getattr(cls, "login_ip_guard", False) or getattr(view_func, "login_ip_guard", False)
                or route in GUARDED_ROUTES)


def _identifier(request):
    """The account a CAPTCHA-route body names, as typed."""
    return sign_in_target.identifier_in(sign_in_target.body(request), request)


def _blocked(route, retry_after):
    if route == ADMIN_LOGIN:
        response = HttpResponse("Too many failed sign-ins from this network. Try again later.",
                                status=429, content_type="text/plain")
    else:
        response = JsonResponse({"detail": gettext("Too many failed sign-ins from your network. Try again later."),
                                 "code": IP_BLOCKED}, status=429)
    if retry_after:
        response["Retry-After"] = str(int(retry_after))
    return response


def _unreadable(route, status):
    detail, code = ((gettext("This sign-in request is too large."), "payload_too_large")
                    if status == sign_in_target.TOO_LARGE
                    else (gettext("Send the sign-in as JSON or as a form."), "unsupported_media_type"))
    if route == ADMIN_LOGIN:
        return HttpResponse(detail, status=status, content_type="text/plain; charset=utf-8")
    return JsonResponse({"detail": detail, "code": code}, status=status)


def _captcha_refusal(code, action, page=""):
    detail = ("Complete the CAPTCHA to continue." if code == CAPTCHA_REQUIRED
              else "The CAPTCHA could not be verified. Try again.")
    return JsonResponse({"detail": detail, "code": code, "turnstile_site_key": settings.TURNSTILE_SITE_KEY,
                         "turnstile_action": action, **({"turnstile_page": page} if page else {})}, status=400)


def _audit_captcha_failure(source):
    from apps.audit import services as audit

    key = source.key or "unknown"
    try:  # one row per source per window, so garbage tokens cannot flood the audit log
        if not cache.add(f"sec:capaudit:{key}", 1, settings.LOGIN_IP_BLOCK_WINDOW_SECONDS):
            return
    except Exception:
        logger.warning("ip_guard_cache_unavailable", exc_info=True)
    audit.record(None, "auth.captcha_failed", target_type="accounts.ipautoblock", meta={"ip_key": key})


def _captcha(request, source, action, hosts):
    """None when the token passes (or Cloudflare is unreachable in open mode), else a 400, or a 429 after many
    refused tokens from this network: then Cloudflare is not asked (``captcha_refusals``)."""
    if turnstile.token(request) and (wait := captcha_refusals.wait_seconds(request, source)):
        return _blocked("", wait)
    result = turnstile.verify(request, action, hosts, str(source.address or ""))
    if result == turnstile.OK:
        setattr(request, secret_guess.CAPTCHA_SOLVED, True)
        return None
    if result == turnstile.UNAVAILABLE and settings.TURNSTILE_FAIL_MODE == "open":
        return None
    if result == turnstile.MISSING:
        return _captcha_refusal(CAPTCHA_REQUIRED, action, turnstile.other_page(request, hosts))
    if result == turnstile.INVALID:
        captcha_refusals.record(request, source)
    _audit_captcha_failure(source)
    return _captcha_refusal(CAPTCHA_FAILED, action, turnstile.other_page(request, hosts))


def _captcha_needed(request, source):
    mode = turnstile.space_mode(turnstile.page_host(request))
    if mode == "always":
        return True
    body = sign_in_target.body(request)
    if ip_guard.failures(source, sign_in_target.counted_name(body, request)) >= settings.TURNSTILE_AFTER_FAILURES:
        return True
    return secret_guess.network_spent(request) and not ip_guard.device_bypasses_auto_block(request)


class LoginIPGuardMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        pending = getattr(request, ip_guard.PENDING_BLOCK, None)
        if pending is not None:
            try:
                ip_guard.block(pending)
            except Exception:
                logger.exception("ip_auto_block_failed")
        return response

    def process_view(self, request, view_func, view_args, view_kwargs):
        match = getattr(request, "resolver_match", None)
        route = getattr(match, "view_name", None)
        if request.method == "OPTIONS" or not guarded(view_func, route):
            return None
        source = ip_guard.client_source(request)
        verdict, retry_after = ip_rules.decision(source.address)
        if verdict == IP_DENY:
            return _blocked(route, retry_after)
        if request.method in _UNSAFE and (unreadable := sign_in_target.refusal(request)):
            return _unreadable(route, unreadable)
        action = turnstile.CAPTCHA_ROUTES.get(route)
        hosts = turnstile.token_hosts(request, route) if action and request.method in _UNSAFE else frozenset()
        if verdict != IP_ALLOW:
            block = ip_guard.active_block(source)
            if block is not None and not ip_guard.device_bypasses_auto_block(request):
                # A blocked source gets the CAPTCHA instead of the 429 only on a page of ours.
                if hosts and turnstile.verified_host(request):
                    return _captcha(request, source, action, hosts)
                return _blocked(route, max(1, (block.blocked_until - timezone.now()).total_seconds()))
        if hosts and _captcha_needed(request, source):
            return _captcha(request, source, action, hosts)
        return None

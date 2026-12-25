"""Optional Cloudflare Turnstile on sign-in (#62: shown after failures, off until keys).

Off until BOTH keys are set. A request from an origin this deployment verifiably serves
(``passkeys.rp_id.is_trusted_origin``: the app URL, a platform staff origin, or a space's
verified custom domain) is asked for a token of that page. When ``TURNSTILE_HOSTNAMES`` is set and does not list the
page, it is asked all the same, for a token of a listed page, and the refusal names that page (``other_page``): a
page forgotten in the list never switches the CAPTCHA off (aud-security r3 R3).
Leaving the ``Origin`` out, or naming one we do not serve, is no way around it (decision 2260): such a
request is asked too, for a token solved on one of our own pages. The one exception is a request with
no ``Origin`` on a route the phone apps share (all but ``WEB_ONLY_ROUTES``): an app cannot show the
widget, and it signs in at the device doors, which are never asked (attestation is its proof).

When it is active, a token is required on the CAPTCHA routes (``CAPTCHA_ROUTES``: password
sign-in, sign-up, password reset and emailed-code requests):
- after ``TURNSTILE_AFTER_FAILURES`` failures from the source or for the account
  (the platform rule whenever Turnstile is on);
- always, on a space's verified custom domain whose ``security.captcha_on_sign_in`` is
  ``always`` (the space can only tighten the platform rule);
- instead of the 429, for a source under an automatic block (never a deny rule).

The browser sends the token in the ``X-Turnstile-Token`` header (or the
``cf-turnstile-response`` form field). It is checked server-side with ``siteverify``
(3 s): ``success``, the expected ``action`` and ``hostname``. Only a real outage (no answer, or a
5xx) counts as unreachable, where ``TURNSTILE_FAIL_MODE=open`` (default) lets the request through.
Any other answer decides: a 4xx, or a refused secret key, means that this server's own request or key
is wrong, so the token is refused and the operator is told (``refused_by_cloudflare``: an error in the
log, the platform console's Login methods page and the operator mail). Nobody is locked out for good:
``/control/login/``, the phone apps, passkeys and sign-in providers never ask for the CAPTCHA.
"""

import logging
from urllib.parse import urlsplit

import httpx
from django.conf import settings
from django.core.cache import cache
from django.utils.crypto import salted_hmac

from apps.admin_api.request_parsing import request_media_type

logger = logging.getLogger(__name__)
SITEVERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
TIMEOUT_SECONDS = 3
TOKEN_HEADER = "X-Turnstile-Token"
TOKEN_FIELD = "cf-turnstile-response"
OK, MISSING, INVALID, UNAVAILABLE = "ok", "missing", "invalid", "unavailable"
#: siteverify ``error-codes`` that speak about the visitor's token, never about our key or request.
_TOKEN_ERRORS = frozenset({"missing-input-response", "invalid-input-response", "timeout-or-duplicate"})
_REFUSED_KEY, _REFUSED_SECONDS = "sec:turnstile:refused", 6 * 3600
# Route name -> the widget action the token must carry.
CAPTCHA_ROUTES = {
    "auth-login": "login",
    "auth-member-sign-up": "signup",
    "auth-forgot-password": "reset",
    "auth-reset-password": "reset",
    "auth-phone-login-start": "code",
    "auth-email-verification-resend": "code",
    "auth-account-merge-start": "code",
    "auth-login-code-resend": "code",  # S-B
}


# The password door of the web: the phone apps have ``auth/device/login`` instead.
WEB_ONLY_ROUTES = frozenset({"auth-login"})


def configured():
    return bool(settings.TURNSTILE_SITE_KEY and settings.TURNSTILE_SECRET_KEY)


def verified_host(request):
    """The host of the request's Origin when this deployment verifiably serves it, else ""."""
    from apps.accounts.passkeys.rp_id import is_trusted_origin, normalize_origin

    origin = normalize_origin(request.headers.get("Origin", ""))
    if not origin or not is_trusted_origin(origin):
        return ""
    return urlsplit(origin).hostname or ""


def listed_hosts():
    """``TURNSTILE_HOSTNAMES`` in lower case; empty means that every page of ours may show the widget."""
    return frozenset(name.strip().lower() for name in settings.TURNSTILE_HOSTNAMES if name.strip())


def other_page(request, hosts):
    """The address of a page that can show the widget when the page this request comes from cannot, else ``""``."""
    host = verified_host(request)
    if not host or not hosts or host in hosts:
        return ""
    from apps.accounts.passkeys.rp_id import static_origins

    ours = [origin for origin in static_origins() if urlsplit(origin).hostname in hosts]
    return ours[0] if ours else f"https://{sorted(hosts)[0]}"


def token_hosts(request, route):
    """The hosts a token may have been solved on for this request; empty when it is not asked for one."""
    if not configured() or route not in CAPTCHA_ROUTES:
        return frozenset()
    allowed = listed_hosts()
    host = verified_host(request)
    if host:
        return frozenset({host}) if not allowed or host in allowed else allowed
    if not request.headers.get("Origin") and route not in WEB_ONLY_ROUTES:
        return frozenset()
    from apps.accounts.passkeys.rp_id import is_trusted_origin, static_hosts
    if allowed:
        return allowed
    called = page_host(request)  # a space's own address serves its page too
    # With no page of ours at all there is no widget to solve, so the rule cannot apply.
    return static_hosts() | (frozenset({called}) if is_trusted_origin(f"https://{called}") else frozenset())


def page_host(request):
    """The host whose space rule applies: the page's, or the address called when no page of ours is named."""
    return verified_host(request) or (urlsplit(f"//{request.get_host()}").hostname or "")


def space_mode(host):
    """``security.captcha_on_sign_in`` of the space whose VERIFIED custom domain is ``host``."""
    from apps.accounts.login_security_contract import CAPTCHA_ON_SIGN_IN
    from apps.makerspaces.models import Makerspace
    from apps.makerspaces.security_settings_person import space_value

    space = Makerspace.objects.filter(
        frontend_domain__iexact=host, frontend_domain_status=Makerspace.DomainStatus.VERIFIED).first()
    if space is None:
        return "off"
    try:
        return space_value(space, CAPTCHA_ON_SIGN_IN)
    except Exception:
        logger.warning("captcha_policy_unreadable", exc_info=True)
        return "off"


def token(request):
    value = request.headers.get(TOKEN_HEADER) or ""
    if not value and request_media_type(request) in ("application/x-www-form-urlencoded", "multipart/form-data"):
        value = request.POST.get(TOKEN_FIELD, "")
    return value.strip()[:2048]


def _transport():
    """Tests replace this with an ``httpx.MockTransport``; production uses the network."""
    return None


def _key_mark():
    """Names the secret key in use without showing it: a corrected key ends the report at once."""
    return salted_hmac("accounts.turnstile", settings.TURNSTILE_SECRET_KEY, algorithm="sha256").hexdigest()[:16]


def refused_by_cloudflare():
    """True while Cloudflare's last word about this server's present key or request was a refusal."""
    try:
        return configured() and cache.get(_REFUSED_KEY) == _key_mark()
    except Exception:
        logger.warning("turnstile_state_unreadable", exc_info=True)
        return False


def _remember_refusal(refused):
    try:
        cache.set(_REFUSED_KEY, _key_mark(), _REFUSED_SECONDS) if refused else cache.delete(_REFUSED_KEY)
    except Exception:
        logger.warning("turnstile_state_unwritable", exc_info=True)


def _report_our_fault(status, body):
    """A refusal that is not about the visitor's token is ours to repair: say so, never with the token or the key."""
    codes = body.get("error-codes") if isinstance(body, dict) else None
    codes = {str(code)[:60] for code in codes} if isinstance(codes, list) else set()
    if codes & _TOKEN_ERRORS or status == 200 and not codes or codes == {"internal-error"}:
        return
    logger.error("turnstile_refused_by_cloudflare", extra={"status": status, "error_codes": sorted(codes)[:5]})
    if status != 429:  # too many checks for the moment: nothing the operator has to repair
        _remember_refusal(True)


def verify(request, action, hosts, remote_ip):
    """``OK``, ``MISSING``, ``INVALID`` or ``UNAVAILABLE`` for this request's token."""
    value = token(request)
    if not value:
        return MISSING
    data = {"secret": settings.TURNSTILE_SECRET_KEY, "response": value}
    if remote_ip:
        data["remoteip"] = remote_ip
    try:
        with httpx.Client(timeout=TIMEOUT_SECONDS, transport=_transport()) as client:
            response = client.post(SITEVERIFY_URL, data=data)
    except httpx.HTTPError:
        response = None
    if response is None or response.status_code >= 500:
        logger.warning("turnstile_unavailable")
        return UNAVAILABLE
    try:
        body = response.json()
    except ValueError:
        body = None
    if response.status_code != 200 or not isinstance(body, dict) or body.get("success") is not True:
        _report_our_fault(response.status_code, body)
        return INVALID
    if refused_by_cloudflare():
        _remember_refusal(False)
    if body.get("action") != action or str(body.get("hostname", "")).lower() not in hosts:
        return INVALID
    return OK

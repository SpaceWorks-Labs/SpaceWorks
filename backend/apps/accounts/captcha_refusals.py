"""How many refused CAPTCHA tokens one client network may send to Cloudflare (aud-security r5 R2).

Every made-up token costs a question to Cloudflare, and a worker that waits for the answer. Only refused tokens are
counted, in fixed windows. Many people can sit behind one address (a school), so one of them cannot shut the door for
the others: past the network's share each named account still has a small share of its own, up to a ceiling for
floods that invent names. The account's own remembered device and a network under an ALLOW rule are never refused.
A cache outage counts nothing and refuses nothing.
"""

import logging
import time

from apps.accounts import ip_guard, ip_rules, sign_in_target, turnstile
from apps.accounts.login_security_contract import IP_ALLOW

logger = logging.getLogger(__name__)
WINDOW_SECONDS = 600
NETWORK_LIMIT, ACCOUNT_LIMIT, NETWORK_CEILING = 30, 3, 300


def _keys(request, source):
    """The network's counter and the one of the account named from that network."""
    window = int(time.time() // WINDOW_SECONDS)
    named = ip_guard.account_key(sign_in_target.identifier_in(sign_in_target.body(request), request))
    return f"sec:capr:{source.key}:{window}", f"sec:capr:{source.key}:{named}:{window}"


def record(request, source):
    """Cloudflare refused this token. While it refuses our own key, no visitor is to blame."""
    if not source.countable or not source.key or turnstile.refused_by_cloudflare():
        return
    try:
        for key in _keys(request, source):
            ip_guard._incr(key, WINDOW_SECONDS)
    except Exception:  # cache outage: fail open
        logger.warning("captcha_refusal_cache_unavailable", exc_info=True)


def wait_seconds(request, source):
    """0 when Cloudflare may be asked, else the seconds until this network may try again."""
    if not source.countable or not source.key:
        return 0
    network, account = _keys(request, source)
    refused = ip_guard._read(network)
    if refused < NETWORK_LIMIT or refused < NETWORK_CEILING and ip_guard._read(account) < ACCOUNT_LIMIT:
        return 0
    if ip_rules.decision(source.address)[0] == IP_ALLOW or ip_guard.device_bypasses_auto_block(request):
        return 0
    return WINDOW_SECONDS - int(time.time()) % WINDOW_SECONDS

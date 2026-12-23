"""HTTPS requests pinned to a validated public address (decision 1054, V1).

`assert_public_jwks_host` resolves a name and `requests` resolves it again, so a host whose DNS flips
between the two (rebinding) could receive a request, and the Clerk client secret, on an internal
address. `pinned_request` resolves ONCE, refuses unless every address is public and the port is 443,
then connects to the first validated address. TLS still verifies against the original hostname
(SNI and certificate check), the Host header is the original name, and redirects are never followed.
"""

import ipaddress
import socket
from urllib.parse import urlsplit, urlunsplit

import requests
from requests.adapters import HTTPAdapter

from apps.outbound_policy import refusal


class PinnedHostRefused(OSError):
    """The host is not a public HTTPS endpoint. An OSError so every caller's fail-closed branch catches it."""


def resolve_public(host):
    """The first address of ``host`` once EVERY resolved address passes the shared outbound policy."""
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
        addresses = [ipaddress.ip_address(info[4][0]) for info in infos]
    except (ValueError, OSError):
        raise PinnedHostRefused("unresolvable") from None
    if not addresses or any(refusal(address) for address in addresses):
        raise PinnedHostRefused("not public")
    return str(addresses[0])


class _PinnedAdapter(HTTPAdapter):
    def __init__(self, host, **kwargs):
        self._host = host
        super().__init__(**kwargs)

    def init_poolmanager(self, connections, maxsize, block=False, **pool_kwargs):
        pool_kwargs.update(server_hostname=self._host, assert_hostname=self._host)
        super().init_poolmanager(connections, maxsize, block=block, **pool_kwargs)


def pinned_request(method, url, **kwargs):
    kwargs["allow_redirects"] = False
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.port not in (None, 443):
        raise PinnedHostRefused("not https on 443")
    address = resolve_public(parts.hostname)
    netloc = f"[{address}]" if ":" in address else address
    headers = dict(kwargs.pop("headers", None) or {})
    headers["Host"] = parts.hostname
    session = requests.Session()
    session.mount("https://", _PinnedAdapter(parts.hostname))
    return session.request(
        method, urlunsplit(parts._replace(netloc=netloc)), headers=headers, **kwargs
    )

"""Shared client-IP resolution for DRF throttles and django-axes."""

import ipaddress

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from rest_framework.settings import api_settings
from rest_framework.throttling import BaseThrottle


_address_ident = BaseThrottle.get_ident


def client_network(ident):
    """The client an address stands for: an IPv6 /64, which one person controls, else the address itself.

    Anything that is not one IPv6 address (IPv4, an unparsable header, DRF's joined chain) is unchanged, and an
    IPv4-mapped address is its IPv4 address, so mapped clients never share one bucket.
    """
    try:
        address = ipaddress.ip_address(str(ident or "").strip())
    except ValueError:
        return ident
    if address.version == 4:
        return ident
    if address.ipv4_mapped:
        return str(address.ipv4_mapped)
    return str(ipaddress.ip_network(f"{address}/64", strict=False).network_address)


def install_network_idents():
    """Every per-IP throttle counts an IPv6 client by its /64 (aud-security P2-F7).

    DRF's own classes call ``BaseThrottle.get_ident`` too, so the rule is set there, once, for all of them.
    """
    BaseThrottle.get_ident = lambda self, request: client_network(_address_ident(self, request))


def get_axes_client_ip(request):
    """The failed-sign-in lockout key: the same client network the throttles count."""
    return client_network(get_throttle_client_ip(request))


def get_throttle_client_ip(request):
    """Resolve exactly the address DRF uses for its configured proxy count (never aggregated: rules match it)."""
    if settings.AXES_IPWARE_PROXY_COUNT != api_settings.NUM_PROXIES:
        raise ImproperlyConfigured(
            "AXES_IPWARE_PROXY_COUNT and REST_FRAMEWORK['NUM_PROXIES'] must match."
        )
    return _address_ident(BaseThrottle(), request)

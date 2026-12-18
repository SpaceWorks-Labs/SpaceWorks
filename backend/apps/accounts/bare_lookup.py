"""One 404 body for "this id is missing" and "this id is not yours" (decisions 733, 1235).

Django's `get_object_or_404` passes its message ("No QrCode matches the given query.") through DRF, while the
refusals that hide a foreign or out-of-reach row (`deny_local`, `gate_local_action`, a bare `NotFound()`) read
"Not found.". A route that mixes the two tells the caller which ids exist elsewhere. Use `get_or_bare_404`
wherever a lookup is followed by such a bare refusal, so every 404 of the route has the same bytes.
"""
from django.http import Http404
from django.shortcuts import get_object_or_404


__all__ = ("get_object_or_404", "get_or_bare_404")  # the stock helper is re-exported so one import line serves both


def get_or_bare_404(queryset, *args, **kwargs):
    """`get_object_or_404`, but the miss is a bare `Http404` (no message), the body `deny_local` gives."""
    try:
        return get_object_or_404(queryset, *args, **kwargs)
    except Http404:
        raise Http404 from None

"""Shared engine of the FLOW-MACH tenancy sweeps (GAP-MACH2, decisions 1168/1150).

For every id-addressed staff route a real object is created in a FOREIGN space; a staff member of the HOME space calls
the route with the foreign id and with a missing id. The two answers must be byte-identical (status AND body) and must
be a refusal -- otherwise the route is an existence oracle. A control call with the home object proves the harness is
real: the route does not refuse it as a concealed 404 or a module/feature gate. Mismatches are never pinned.
"""
from uuid import UUID

from django.core.cache import cache
from django.urls import reverse

MISSING_INT = 2_147_000_000
MISSING_UUID = UUID("00000000-0000-4000-8000-00000000dead")
GATES = {"module_disabled", "feature_disabled"}


def missing(value):
    if isinstance(value, str):
        return "gm2x-no-such-key"  # slug-addressed routes (GAP-MACH2B)
    return MISSING_UUID if isinstance(value, UUID) else MISSING_INT


def resolve(spec, tokens):
    """spec {param: token}; tokens {token: value}."""
    return {param: tokens[token] for param, token in spec.items()}


def absent(spec, tokens):
    """The same kwargs with every foreign id replaced by a missing id of the same type."""
    return {param: (missing(tokens[token]) if token.startswith("foreign") else tokens[token])
            for param, token in spec.items()}


def send(client, name, method, kwargs, body=None, query=""):
    cache.clear()
    return getattr(client, method.lower())(reverse(name, kwargs=kwargs) + query, body or {}, format="json")


def pair(response):
    data = getattr(response, "data", None)
    code = data.get("code") if isinstance(data, dict) else None
    code = code if isinstance(code, str) else None
    return response.status_code, code


def home_of(spec):
    return {p: t.replace("foreign", "home") for p, t in spec.items()}


def prove_tenancy(client, name, method, spec, tokens, body=None, expect=(404, "not_found"), control=True):
    foreign = send(client, name, method, resolve(spec, tokens), body)
    gone = send(client, name, method, absent(spec, tokens), body)
    assert (foreign.status_code, foreign.content) == (gone.status_code, gone.content), (
        name, method, "existence oracle", pair(foreign), pair(gone), foreign.content[:200], gone.content[:200])
    assert pair(foreign) == expect, (name, method, "not a concealed refusal", pair(foreign))
    if not control:
        return  # the whole route is behind an actor gate the home object cannot pass either
    control = send(client, name, method, resolve(home_of(spec), tokens), body)
    assert pair(control) != expect and pair(control)[1] not in GATES, (
        name, method, "control with the home object is itself concealed or gated", pair(control))

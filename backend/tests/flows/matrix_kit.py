"""Authoring kit for ``matrix_<module>.py`` registries (decision 1123).

A registry file exports ``EDIT_FLOW_MATRIX = {key: E(...), ...}`` where ``key`` is
``(route_name, "PATCH")``, ``("control-action", "<app>.<model>.<action>")`` or ``("command", "<name>")``.

``E(obj, states=..., na=..., roles=..., tenancy=..., seen=...)``

* ``obj``      -- a name in ``states.STATES``: the object whose state decides what the route may do.
* ``states``   -- ``{state: [node ids]}``: tests that drive the route with the object in that state,
                  allowed AND refused. Every state of ``obj`` not listed here, and not in ``na``, is
                  filled in as ``UNCOVERED`` so the guard's gap report is the work list.
* ``na``       -- ``{state: "reviewed reason"}``: the state cannot occur for this route. Also accepts
                  the keys ``"roles"`` / ``"tenancy"`` for a route that has no role gate (public) or
                  no object id in its path (collection create).
* ``roles``    -- node id(s) of the role-family matrix (decision 1094) for the route.
* ``tenancy``  -- node id(s) proving a foreign id gets the identical 404.
* ``seen``     -- route-level evidence not yet tied to a state: tests that drive the route at all
                  (seeded by static scan; the owning lane promotes them into ``states``).
"""
from __future__ import annotations

UNCOVERED = "UNCOVERED"


def E(obj, states=None, na=None, roles=None, tenancy=None, seen=None):
    return {
        "object": obj,
        "states": dict(states or {}),
        "na": dict(na or {}),
        "roles": list(roles) if roles else UNCOVERED,
        "tenancy": list(tenancy) if tenancy else UNCOVERED,
        "seen": list(seen or []),
    }

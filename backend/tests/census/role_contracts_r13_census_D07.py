"""R13 per-route contracts (D07-HARNESS, decision 1064): one view class mounted under several URL names.

A class-level policy key is `(module.Class, VERB)`. Some views are mounted twice with different authority (the public page
editor and its assets are served for a makerspace under `makerspace-public-page-*` and for an organization under
`organization-public-page-*`). A route-level row carries `(module, Class, "VERBS", "url-name", clauses)` and is keyed
`(module.Class, VERB, url-name)`; `d07_authority.policy_for` prefers it over a class row, and the merger refuses a key that
exists at both levels, so a class row can never silently shadow a route row (or the other way round).

Shards are `role_contracts_r13_NN_census_D07.py` with a `ROUTE_ROWS` tuple (they may also hold class-level `ROWS`, merged
by `role_contracts_r5_census_D07`).
"""
from importlib import import_module
from pathlib import Path

ROUTE_POLICY = {}
_SHARDS = [*Path(__file__).parent.glob("role_contracts_r13_[0-9]*_census_D07.py"),
           *Path(__file__).parent.glob("role_contracts_r14b_[0-9]*_census_D07.py"),  # round 14 lane B (booking-context routes)
           *Path(__file__).parent.glob("role_contracts_r14d_[0-9]*_census_D07.py")]  # round 14 lane D (loan-context routes)
for _path in sorted(_SHARDS, key=lambda path: path.name):
    for _module, _cls, _methods, _name, _clauses in getattr(import_module("tests.census." + _path.stem), "ROUTE_ROWS", ()):
        for _method in _methods.split():
            _key = (_module + "." + _cls, _method, _name)
            assert _key not in ROUTE_POLICY, ("Duplicate route policy key", _key)
            ROUTE_POLICY[_key] = _clauses

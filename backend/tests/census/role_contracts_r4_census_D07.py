"""R4 reviewed callback/verb contracts (CENSUS-D07-CLOSE round 4), numbered shards merged into one POLICY.

Each shard row is (module, class, "VERBS", clauses) read by hand from the handler's real authority code, with the
decided outcome per role (593: standing without the action -> 403 after the module gate; foreign/missing -> 404;
INVARIANTS-decided exceptions cited in the shard header). Kinds: all / any / filter / machine / grant exactly as
`adapters/d07_authority.py`; a row the handler does not honour fails `verify_policy` or the role matrix loudly.
"""
from importlib import import_module

SHARDS = ("role_contracts_r4_01_census_D07", "role_contracts_r4_02_census_D07",
          "role_contracts_r4_03_census_D07")

POLICY = {}
for _name in SHARDS:
    for _module, _cls, _methods, _clauses in import_module("tests.census." + _name).ROWS:
        for _method in _methods.split():
            _key = (_module + "." + _cls, _method)
            assert _key not in POLICY, ("Duplicate R4 policy key", _key)
            POLICY[_key] = _clauses

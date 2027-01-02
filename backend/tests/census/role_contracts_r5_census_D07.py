"""R5/R6 reviewed callback/verb contracts (CENSUS-D07-CLOSE rounds 5 and 6): every lane shard merged into one POLICY.

Shards are `role_contracts_r[56]_[ab]_NN_census_D07.py` in this directory (sorted glob); each holds ROWS of
(module, class, "VERBS", clauses) read by hand from the handler's real authority code, in the R3/R4 format.

Round 6 (decision 717): a row whose clauses include `("decided_404", actions)` is a gate that docs/INVARIANTS.md decides
to answer 404 for a role with standing; such a row carries a FIFTH element, `(section, quoted_rule)`, and the merger
refuses a decided_404 row without one (and a citation on a row without one). `CITATIONS` maps the callback key to it;
`test_decided_404_census_D07.py` proves each quote is verbatim under that INVARIANTS section.
"""
from importlib import import_module
from pathlib import Path

POLICY = {}
CITATIONS = {}
_SHARDS = [*Path(__file__).parent.glob("role_contracts_r[56]_[ab]_*_census_D07.py"),
           *Path(__file__).parent.glob("role_contracts_r7_[0-9]*_census_D07.py"),  # round 7 (decision 724)
           *Path(__file__).parent.glob("role_contracts_r8_[ab]_[0-9]*_census_D07.py"),  # round 8 (lanes A and B)
           *Path(__file__).parent.glob("role_contracts_r9_[ab]_[0-9]*_census_D07.py"),  # round 9 (lanes A and B)
           *Path(__file__).parent.glob("role_contracts_r10_[0-9]*_census_D07.py"),  # round 10 (D07 closer)
           *Path(__file__).parent.glob("role_contracts_r11_[0-9]*_census_D07.py"),  # round 11 (D07 closer)
           *Path(__file__).parent.glob("role_contracts_r12_[0-9]*_census_D07.py"),  # round 12 (D07-CLASSIFY)
           *Path(__file__).parent.glob("role_contracts_r13_[0-9]*_census_D07.py"),  # round 13 (D07-HARNESS)
           *Path(__file__).parent.glob("role_contracts_r14c_[0-9]*_census_D07.py"),
           *Path(__file__).parent.glob("role_contracts_r14a_[0-9]*_census_D07.py"),
           *Path(__file__).parent.glob("role_contracts_r14b_[0-9]*_census_D07.py"),
           *Path(__file__).parent.glob("role_contracts_r14e_[0-9]*_census_D07.py"),  # round 14 area lanes A and E
           *Path(__file__).parent.glob("role_contracts_r14d_[0-9]*_census_D07.py")]  # round 14 lane D (events, operations)
for _path in sorted(_SHARDS, key=lambda path: path.name):
    for _row in import_module("tests.census." + _path.stem).ROWS:
        _module, _cls, _methods, _clauses = _row[:4]
        _cited = any(kind == "decided_404" for kind, _actions in _clauses)
        assert _cited == (len(_row) == 5), ("decided_404 needs exactly one INVARIANTS citation", _row[:3])
        for _method in _methods.split():
            _key = (_module + "." + _cls, _method)
            assert _key not in POLICY, ("Duplicate R5/R6 policy key", _key)
            POLICY[_key] = _clauses
            if _cited:
                CITATIONS[_key] = _row[4]

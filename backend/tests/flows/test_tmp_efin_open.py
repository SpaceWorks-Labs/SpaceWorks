import pytest
from tests.flows import guard_core
from tests.flows.matrix_kit import UNCOVERED
from tests.flows.states import object_states


def test_dump(capsys):
    reg, owner, _ = guard_core.load_registry()
    mods = {"events", "events_2", "events_3"}
    with capsys.disabled():
        print("\nOPENDUMP-START")
        tab = guard_core.gaps(reg, owner, object_states)
        print({m: r for m, r in tab.items() if m.startswith("events")})
        for k, e in reg.items():
            if not owner.get(k, "").startswith("events"):
                continue
            st = [s for s in object_states(e["object"]) if s not in e["na"] and e["states"].get(s, UNCOVERED) == UNCOVERED]
            r = e["roles"] == UNCOVERED and "roles" not in e["na"]
            t = e["tenancy"] == UNCOVERED and "tenancy" not in e["na"]
            if st or r or t:
                print("OPEN", owner[k], k[0], k[1], st, "ROLES" if r else "", "TENANCY" if t else "")
        print("OPENDUMP-END")

"""Write `inv_pins_D07.json` from a qualification run's `-v` log (never hand-edited).

    python -m tests.census.inv_record_D07 [--shard lane_a] <log>...

`--shard lane_a` writes inv_pins_lane_a_D07.json (a lane's own file, so lanes never edit the same JSON).
`--drop kind:name-prefix` (repeatable, before the logs) un-pins every case of that kind whose route name starts with the prefix: use it
for a family whose cases pass in one order and fail in another (shared family seed state), never to hide a red.

A case id is pinned when every parameter of it (each transport) PASSED in the log. Cases seen in the log and not
all-passing are removed from the pins, so a re-qualification of a subset never keeps a stale pin.
"""
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

from tests.census.inv_pins_D07 import KINDS, PINS_PATH

LINE = re.compile(r"^tests/census/(\S+?)::(\w+)\[(.*)\] (PASSED|FAILED|ERROR|XFAIL|XPASS|SKIPPED)")
TRANSPORT = re.compile(r"^(browser|native)-")
TESTS = {"test_inv_control_D07.py": "control", "test_inv_protocol_D07.py": "protocol",
         "test_inv_tenantless_D07.py": "tenantless", "test_inv_slots_D07.py": "slots", "test_inv_gate_D07.py": "gate",
         "test_inv_relations_D07.py": "serializer", "test_inv_platform_D07.py": "platform"}


def tests():
    """The probe files a log is read for: the six standard ones plus every shard's `PIN_TESTS` export
    (`{"test_inv_lane_e_01_D07.py": "slots", ...}`: lane-owned probe file -> the pin kind its passing cases credit)."""
    from tests.census.inv_lanes_D07 import merged
    return {**TESTS, **merged("PIN_TESTS")}


def main(argv):
    path, drops = PINS_PATH, []
    known = tests()
    while argv and argv[0] in {"--shard", "--drop"}:
        if argv[0] == "--shard":
            path = PINS_PATH.with_name("inv_pins_" + argv[1] + "_D07.json")
        else:
            drops.append(tuple(argv[1].split(":", 1)))
        argv = argv[2:]
    seen = defaultdict(lambda: defaultdict(list))
    for log in argv:
        for raw in Path(log).read_text(encoding="utf-8", errors="replace").splitlines():
            match = LINE.match(raw)
            if not match or match[1] not in known:
                continue
            ident = TRANSPORT.sub("", match[3])
            if known[match[1]] == "platform":  # one case proves every path slot of the route, else the route is tenantless
                slots = [name for _c, name in re.findall(r"<(\w+):(\w+)>", ident.split("@@")[2])
                         if name not in {"makerspace_id", "makerspace_pk"}]
                for target in ([ident + "@@" + name for name in slots] or [ident]):
                    seen["slots" if slots else "tenantless"][target].append(match[4])
                continue
            seen[known[match[1]]][ident].append(match[4])
    pins = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    for kind in KINDS:
        current = set(pins.get(kind, ()))
        for ident, outcomes in seen.get(kind, {}).items():
            if all(outcome == "PASSED" for outcome in outcomes):
                current.add(ident)
            else:
                current.discard(ident)
        current = {entry for entry in current
                   if not any(kind == dropped and entry.split("@@")[0].split(":")[-1].startswith(prefix) for dropped, prefix in drops)}
        pins[kind] = sorted(current)
    path.write_text(json.dumps(pins, indent=0, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print({kind: len(pins[kind]) for kind in KINDS})


if __name__ == "__main__":
    main(sys.argv[1:])

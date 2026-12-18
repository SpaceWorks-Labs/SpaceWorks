"""Build exact creator joins from v2 spy logs; untyped legacy observations earn no credit.

Run from backend/: python tests/census/build_creator_joins_map_census_D01.py [--prune-proven] <log files>.
Only an observation and passing call from the SAME log AND run may join.
"""
import argparse
import json
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, ".")

from tests.census.creator_sites_census_D01 import roots, sites, transport_of

PHASES = frozenset({"refused", "admitted", "last_slot"})


def join_id(site, key, root, transport):
    return json.dumps([site, key, root, transport], separators=(",", ":"))


def passing_observations(lines):
    observations, reports = [], {}
    for line in lines:
        marker, separator, payload = line.strip().partition("\t")
        if not separator or marker not in {"CJSPY2", "CJRESULT2"}:
            continue
        row = json.loads(payload)
        identity = (row["run"], row["nodeid"])
        if marker == "CJRESULT2":
            reports.setdefault(identity, {}).setdefault(row["when"], set()).add(row["outcome"])
        else:
            observations.append(row)
    for row in observations:
        outcomes = reports.get((row["run"], row["nodeid"]), {})
        if any(outcomes.get(phase) != {"passed"} for phase in ("setup", "call", "teardown")):
            continue
        if row.get("verified") is not True or row.get("phase") not in PHASES or row.get("when") != "call":
            continue
        if row["phase"] == "refused" and (row.get("no_rows") is not True or not row.get("refusal")):
            continue
        yield row


def build(logs, live=None, creators=None):
    live = sites() if live is None else live
    creators = roots if creators is None else creators
    out = {"version": 2, "sites": {}, "joins": {}, "gaps": {}, "observed_outside_sites": []}
    for site, keys in sorted(live.items()):
        source_roots = list(creators(site))
        out["sites"][site] = {"keys": list(keys), "roots": source_roots}
        for key in keys:
            for root in source_roots:
                transport = transport_of(root)
                identity = join_id(site, key, root, transport)
                out["joins"][identity] = {"site": site, "key": key, "root": root, "transport": transport,
                                           **{phase: [] for phase in sorted(PHASES)}}
    for log, lines in logs:
        for row in passing_observations(lines):
            identity = join_id(row["site"], row["key"], row["root"], row["transport"])
            if identity not in out["joins"]:
                out["observed_outside_sites"].append(row)
                continue
            proof = {"log": str(log), "run": row["run"], "nodeid": row["nodeid"]}
            proofs = out["joins"][identity][row["phase"]]
            if proof not in proofs:
                proofs.append(proof)
            if row["phase"] == "last_slot" and proof not in out["joins"][identity]["admitted"]:
                out["joins"][identity]["admitted"].append(proof)
    for identity, row in out["joins"].items():
        missing = sorted(phase for phase in PHASES if not row[phase])
        if missing:
            out["gaps"][identity] = "Missing verified creator proof: " + ", ".join(missing)
    static = {key for keys in live.values() for key in keys if not key.startswith("<")}
    out["unproven_keys"] = sorted(key for key in static if any(
        row["key"] == key and identity in out["gaps"] for identity, row in out["joins"].items()))
    return out


def prune_proven_pins(out, path):
    proven = out["joins"].keys() - out["gaps"].keys()
    original = path.read_bytes().decode("utf-8")
    pinned = json.loads(original)["pins"]["creator_join_gaps"]
    remaining = [entry for entry in pinned if json.loads(entry) not in proven]
    if remaining != pinned:
        old = '"creator_join_gaps": ' + json.dumps(pinned)
        new = '"creator_join_gaps": ' + json.dumps(remaining)
        assert original.count(old) == 1, "Expected one unchanged creator gap pin list"
        path.write_bytes(original.replace(old, new, 1).encode("utf-8"))
    return len(pinned) - len(remaining)


def main(paths, *, prune_proven=False):
    logs = [(path, Path(path).read_text(encoding="utf-8", errors="replace").splitlines()) for path in paths]
    out = build(logs)
    target = Path(__file__).with_name("creator_joins_census_D01.json")
    target.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print("sites", len(out["sites"]), "joins", len(out["joins"]), "gaps", len(out["gaps"]))
    if prune_proven:
        pins = target.with_name("open_gaps_census_D01.json")
        print("removed proven pins", prune_proven_pins(out, pins))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prune-proven", action="store_true", help="Remove pins backed by all proof phases")
    parser.add_argument("logs", nargs="*")
    args = parser.parse_args()
    main(args.logs, prune_proven=args.prune_proven)

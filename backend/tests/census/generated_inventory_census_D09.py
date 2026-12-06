"""Lossless round-2 accounting for BOTH independent D09 coverage obligations."""
import json
import re
from collections import Counter

from tests.census.completion_inventory_census_D09 import family

CLIENTS = ("browser", "native")
PROVEN = "complete_hostile_http_corpus_proven"


def ordered(candidates):
    candidates = tuple(candidates)
    assert len({op.key for op in candidates}) == len(candidates)
    groups = {op.key: family(op) for op in candidates}
    sizes = Counter(groups.values())
    return sorted(candidates, key=lambda op: (-sizes[groups[op.key]], op.key))


def gap_signatures(candidates, gaps):
    """Round 4: group named gaps by family and normalised fact so a truncated assertion hides nothing."""
    found = Counter()
    for op in candidates:
        if op.key in gaps:
            fact = re.sub(r"\s+", " ", re.sub(r"\d+", "N", json.dumps(gaps[op.key], sort_keys=True, default=str)))
            fact = re.sub(r"[A-Z]+ /\S* \[[^\]]*\]: ", "", fact)  # the route is the mount, not the fact
            fact = re.sub(r"<[^<>]*object at [^<>]*>", "<object>", fact)
            found[(family(op), fact[:200])] += 1
    return found


def accounting(candidates, gaps, proven, *, planned=()):
    keys = {op.key for op in candidates}
    assert set(gaps).isdisjoint(proven)
    assert keys == set(gaps) | set(proven)
    assert set(planned) <= keys
    counts = {}
    for op in candidates:
        row = counts.setdefault(family(op), {"before_missing": 0, "source_plans": 0,
                                            "proven": 0, "remaining": 0})
        row["before_missing"] += 1
        row["source_plans"] += int(op.key in planned)
        row["proven"] += int(op.key in proven)
        row["remaining"] += int(op.key in gaps)
    assert all(row["before_missing"] == row["proven"] + row["remaining"] for row in counts.values())
    assert sum(row["remaining"] for row in counts.values()) == len(gaps)
    return counts


def report(record_property, dimension, candidates, gaps, proven, *, planned=(), outcomes=None, phase="after"):
    counts = accounting(candidates, gaps, proven, planned=planned)
    prefix = "D09_round2_" + dimension + "_" + phase
    totals = {key: sum(row[key] for row in counts.values())
              for key in ("before_missing", "source_plans", "proven", "remaining")}
    named = [{"mount": op.key, "family": family(op), "missing_fact": gaps[op.key]}
             for op in candidates if op.key in gaps]
    assert all(row["missing_fact"] for row in named)
    record_property(prefix + "_family_counts", json.dumps(counts, sort_keys=True, default=str))
    record_property(prefix + "_totals", json.dumps(totals, sort_keys=True))
    record_property(prefix + "_named_gaps", json.dumps(named, sort_keys=True, default=str))
    # JUnit properties are lossless, but setup exceptions previously left text
    # logs with no measurable family totals. Keep each diagnostic line short.
    print("D09_COUNTS " + json.dumps({"dimension": dimension, "phase": phase, **totals}, sort_keys=True), flush=True)
    for name, row in sorted(counts.items()):
        print("D09_FAMILY " + json.dumps({"dimension": dimension, "phase": phase, "family": name, **row},
                                         sort_keys=True), flush=True)
    signatures = gap_signatures(candidates, gaps)
    record_property(prefix + "_gap_signatures", json.dumps(
        [{"family": name, "fact": fact, "mounts": count} for (name, fact), count in sorted(
            signatures.items(), key=lambda item: (-item[1], item[0]))], sort_keys=True))
    for (name, fact), count in sorted(signatures.items(), key=lambda item: (-item[1], item[0]))[:3000]:
        print("D09_GAPFACT " + json.dumps({"dimension": dimension, "phase": phase, "family": name,
                                           "mounts": count, "fact": fact}, sort_keys=True), flush=True)
    if outcomes is not None:
        record_property(prefix + "_clients", json.dumps(outcomes, sort_keys=True, default=str))
    return counts


def client_join(plans, source_gaps, outcomes):
    assert set(plans).isdisjoint(source_gaps)
    assert set(outcomes) == set(plans)
    proven, gaps = set(), dict(source_gaps)
    for key in plans:
        clients = outcomes[key]
        assert set(clients) == set(CLIENTS)
        assert all(isinstance(reason, str) and reason.strip() for reason in clients.values())
        if all(clients[client] == PROVEN for client in CLIENTS):
            proven.add(key)
        else:
            gaps[key] = {client: clients[client] for client in CLIENTS if clients[client] != PROVEN}
    return proven, gaps

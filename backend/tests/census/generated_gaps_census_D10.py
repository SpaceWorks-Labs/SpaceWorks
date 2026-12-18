"""Exact family accounting for all four guards; named facts survive JUnit capture."""
import json


def family(key, owner, label):
    if label in {"state_fields", "state_writers"}:
        parts = key.split(".")
        # Split the largest app along its real source package boundaries.
        if parts[1] in {"events", "payments", "integrations", "operations", "tenant_migration", "makerspaces"}:
            return ".".join(parts[1:3])
        return parts[1]
    return owner.removeprefix("apps.")


def report(universe, cases, reasons, *, label, record_property, gaps=None, baseline=None):
    actual, proven, exempt = set(universe), set(cases), set(reasons)
    missing = actual - proven - exempt
    facts = dict(gaps or {})
    baseline_cases, baseline_reasons = baseline or (cases, reasons)
    before = actual - set(baseline_cases) - set(baseline_reasons)
    counts, named = {}, []
    for key, owner in sorted(universe.items()):
        group = family(key, owner, label)
        row = counts.setdefault(group, {"total": 0, "before_missing": 0, "cases": 0, "reasons": 0, "remaining": 0})
        row["total"] += 1
        row["before_missing"] += int(key in before)
        row["cases"] += int(key in proven)
        row["reasons"] += int(key in exempt)
        row["remaining"] += int(key in missing)
        if key in missing:
            fact = facts.get(key, "owning-service initial-state constructor and complete allowed/refused, "
                             "effect/audit/replay or empty/300-row list policy required")
            named.append({"key": key, "family": group, "missing_fact": fact})
    assert all(row["total"] == row["cases"] + row["reasons"] + row["remaining"] for row in counts.values())
    assert len(named) == len(missing)
    assert all(item["missing_fact"].strip() for item in named)
    assert {item["key"] for item in named} == missing
    record_property("D10_round2_" + label + "_families", json.dumps(counts, sort_keys=True))
    record_property("D10_round2_" + label + "_named_gaps", json.dumps(named, sort_keys=True))
    record_property("D10_round3_" + label + "_families", json.dumps(counts, sort_keys=True))
    record_property("D10_round3_" + label + "_named_gaps", json.dumps(named, sort_keys=True))
    record_property("D10_round4_" + label + "_families", json.dumps(counts, sort_keys=True))
    record_property("D10_round4_" + label + "_named_gaps", json.dumps(named, sort_keys=True))
    record_property("D10_round3_" + label + "_totals", json.dumps({
        "total": len(actual), "before_missing": len(before), "remaining": len(missing),
        "cases": len(actual & proven), "reasons": len(actual & exempt)}, sort_keys=True))
    record_property("D10_round4_" + label + "_totals", json.dumps({
        "total": len(actual), "before_missing": len(before), "remaining": len(missing),
        "cases": len(actual & proven), "reasons": len(actual & exempt)}, sort_keys=True))
    print({"guard": label, "before_missing": len(before), "remaining": len(missing), "families": counts})
    return counts

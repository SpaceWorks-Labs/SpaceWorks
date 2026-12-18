"""Lossless per-mount accounting, also emitted when a behavioral proof fails."""
import json

PROVEN = "success_and_refusal_proven"
CLIENTS = ("browser", "native")


def fact(value):
    result = " ".join(str(value).split())
    assert result, "An unnamed gap cannot account for a write mount"
    return result


def pending(plan):
    return (f"{plan.model._meta.label} / {plan.schema.__module__}.{plan.schema.__name__}: "
            f"{plan.status}, {plan.action}, exact persisted effects and silent refusal not executed")


def accounting(plans, source_gaps, groups, outcomes):
    assert set(plans).isdisjoint(source_gaps)
    assert set(plans) | set(source_gaps) == set(groups)
    assert set(outcomes) == set(plans)
    proven, gaps = set(), dict(source_gaps)
    for key, (_operation, plan) in plans.items():
        clients = outcomes[key]
        assert set(clients) == set(CLIENTS)
        if all(clients[client] == PROVEN for client in CLIENTS):
            proven.add(key)
        else:
            gaps[key] = "; ".join(client + ": " + fact(clients[client]) for client in CLIENTS
                                  if clients[client] != PROVEN)
    assert proven.isdisjoint(gaps)
    assert proven | set(gaps) == set(groups)
    counts = {}
    for key, group in groups.items():
        row = counts.setdefault(group, {"before_missing": 0, "source_plans": 0, "proven": 0, "remaining": 0})
        row["before_missing"] += 1
        row["source_plans"] += int(key in plans)
        row["proven"] += int(key in proven)
        row["remaining"] += int(key in gaps)
    assert all(row["before_missing"] == row["proven"] + row["remaining"] for row in counts.values())
    assert sum(row["remaining"] for row in counts.values()) == len(gaps)
    assert all(fact(reason) == reason for reason in gaps.values())
    return proven, gaps, counts


def report(record_property, plans, source_gaps, groups, outcomes, *, phase):
    proven, gaps, counts = accounting(plans, source_gaps, groups, outcomes)
    named = [{"mount": key, "family": groups[key], "missing_fact": reason} for key, reason in sorted(gaps.items())]
    totals = {field: sum(row[field] for row in counts.values())
              for field in ("before_missing", "source_plans", "proven", "remaining")}
    # This is an optimistic source projection, never behavioral coverage. A
    # constructor, either client or any exact assertion may still fail at runtime.
    projection = {group: {**row, "projected_remaining_if_all_source_plans_prove":
                         row["before_missing"] - row["source_plans"]}
                  for group, row in counts.items()}
    for suffix, value in (("family_counts", counts), ("named_gaps", named), ("totals", totals),
                          ("source_projection", projection)):
        record_property("D11_round4_" + phase + "_" + suffix, json.dumps(value, sort_keys=True))
    print("D11_round4_" + phase + "_family_counts=" + json.dumps(projection, sort_keys=True))
    print("D11_round4_" + phase + "_totals=" + json.dumps(totals, sort_keys=True))
    record_property("D11_round3_" + phase + "_family_counts", json.dumps(counts, sort_keys=True))
    record_property("D11_round3_" + phase + "_named_gaps", json.dumps(named))
    record_property("D11_round3_" + phase + "_totals", json.dumps(totals, sort_keys=True))
    record_property("D11_round3_" + phase + "_client_outcomes", json.dumps([
        {"mount": key, "transports": clients} for key, clients in sorted(outcomes.items())]))
    if phase == "before_execution":
        record_property("D11_round2_source_family_counts", json.dumps({
            group: {field: row[field] for field in ("before_missing", "source_plans")}
            for group, row in counts.items()}, sort_keys=True))
        record_property("D11_round2_source_gaps", json.dumps([
            {"mount": key, "family": groups[key], "missing_fact": reason} for key, reason in sorted(source_gaps.items())]))
    if phase == "after_execution":
        record_property("D11_round4_remaining_count", len(gaps))
        record_property("D11_round3_family_counts", json.dumps(counts, sort_keys=True))
        record_property("D11_round3_named_gaps", json.dumps(named))
        record_property("D11_round3_remaining_count", len(gaps))
        # Keep round-2 consumers readable while reporting the extended generator.
        record_property("D11_round2_family_counts", json.dumps(counts, sort_keys=True))
        record_property("D11_round2_named_gaps", json.dumps(named))
        record_property("D11_round2_client_outcomes", json.dumps([
            {"mount": key, "transports": clients} for key, clients in sorted(outcomes.items())]))
    return proven, gaps

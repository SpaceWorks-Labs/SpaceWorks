"""Compare two complete recordings. Run as a module or directly by path."""

import argparse
import base64
import binascii
import json
import sys
from collections import Counter, defaultdict
from fnmatch import fnmatchcase
from pathlib import Path

if __package__:
    from .r4_allowlist import AUDIT_ADDED_ALLOWLIST, HEAD_CRASH_BODIES, MODULE_OFF_ALLOWLIST, R4_ALLOWLIST
else:
    from r4_allowlist import AUDIT_ADDED_ALLOWLIST, HEAD_CRASH_BODIES, MODULE_OFF_ALLOWLIST, R4_ALLOWLIST


HTTP_FIELDS = {"status", "body_bytes_b64", "side_effects"}
ERROR_FIELDS = {"class", "message"}
OUTCOME_FIELDS = ("status", "body_bytes", "side_effects", "exception", "harness_error")


def _validate_outcome(row):
    fields = row.keys() - {"case_id"}
    if fields == HTTP_FIELDS:
        if type(row["status"]) is not int or not 100 <= row["status"] < 600:
            raise ValueError("invalid HTTP status")
        if not isinstance(row["side_effects"], dict):
            raise ValueError("side_effects must be an object")
        row["body_bytes"] = base64.b64decode(row.pop("body_bytes_b64"), validate=True)
        return
    if fields == {"exception"}:
        error, required = row["exception"], ERROR_FIELDS
    elif fields == {"harness_error"}:
        error, required = row["harness_error"], ERROR_FIELDS | {"phase"}
    else:
        raise ValueError("expected one HTTP, exception or harness error outcome")
    if not isinstance(error, dict) or error.keys() != required or any(type(value) is not str for value in error.values()):
        raise ValueError("invalid error outcome")


def load(path):
    records = {}
    with path.open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            try:
                row = json.loads(line)
                case_id = row["case_id"]
                if not isinstance(case_id, str) or len(case_id.split("/")) != 4 or case_id in records:
                    raise ValueError(f"invalid or duplicate case ID {case_id!r}")
                _validate_outcome(row)
            except (ValueError, KeyError, TypeError, binascii.Error) as error:
                raise ValueError(f"{path}:{line_number}: {error}") from error
            records[case_id] = row
    if not records:
        raise ValueError(f"{path}: empty recording")
    return records


_INTEGRATION_REFUSAL = {
    "audit.AuditLog": {"added": [{"action": "machine_service.agent_report_refused"}], "removed": []},
}


def _unknown_response(current, unknown):
    if current["status"] != unknown["status"]:
        return False
    if current["body_bytes"] == unknown["body_bytes"]:
        if current["side_effects"] == unknown["side_effects"] == {}:
            return True
        return (
            current["case_id"].startswith("integration-job-report-")
            and current["status"] == 409
            and current["side_effects"] == unknown["side_effects"] == _INTEGRATION_REFUSAL
        )
    if current["status"] != 200 or not current["case_id"].startswith("adapter-status-"):
        return False
    # A status miss echoes its request's binding UUID and updates the signing
    # device's liveness. Check the complete JSON wire and effects after replacing
    # those fixture IDs alone.
    for row in (current, unknown):
        data = json.loads(row["body_bytes"])
        if len(data.get("results", ())) != 1 or data["results"][0]["result"] != "unknown_binding":
            return False
        effects = row["side_effects"]
        if set(effects) - {"devices.Device"}:
            return False
    return (
        _status_signature(current) == _status_signature(unknown)
        and _liveness(current) == _liveness(unknown)
    )


def _status_signature(row):
    body = row["body_bytes"]
    binding = json.loads(body)["results"][0]["binding_id"]
    return body.replace(json.dumps(binding).encode(), b'"<binding-id>"', 1)


def _liveness(row):
    return {key: [{field: val for field, val in record.items() if field != "id"} for record in records]
            for key, records in row["side_effects"].get("devices.Device", {}).items()}


def exception_for(case_id, head, current, head_records, current_records):
    route, gate, _, probe = case_id.split("/")
    unknown_id = f"{route}/{gate}/unknown/{probe}"
    original_unknown, unknown = head_records.get(unknown_id), current_records.get(unknown_id)
    if any(row is None or "status" not in row for row in (head, current, original_unknown, unknown)):
        return None
    if not _unknown_response(current, unknown):
        return None
    # Prove the difference is target-dependent in HEAD itself. An allowlist
    # pattern alone cannot excuse a regression shared by hidden and unknown IDs.
    if head["status"] == original_unknown["status"]:
        if head["body_bytes"] == original_unknown["body_bytes"]:
            return None
        if route.startswith("adapter-status-") and head["status"] == 200:
            if _status_signature(head) == _status_signature(original_unknown):
                return None
    return next((entry for entry in R4_ALLOWLIST
                 if head["status"] in entry.head_statuses
                 and any(fnmatchcase(case_id, pattern) for pattern in entry.patterns)), None)


def _input_variant(case_id):
    route, gate, _, probe = case_id.split("/")
    return route, gate, probe


def _audit_rows(effects, model):
    delta = effects.get(model, {"added": [], "removed": []})
    if not isinstance(delta, dict) or delta.keys() != {"added", "removed"}:
        return None
    if any(not isinstance(rows, list) for rows in delta.values()):
        return None
    return {key: Counter(json.dumps(row, sort_keys=True) for row in rows) for key, rows in delta.items()}


def _peer_has_new_audit(model, baseline, candidate):
    if any(row is None or "harness_error" in row for row in (baseline, candidate)):
        return True
    old = _audit_rows(baseline.get("side_effects", {}), model)
    new = _audit_rows(candidate.get("side_effects", {}), model)
    return old is None or new is None or bool(new["added"] - old["added"])


def _audit_added(case_id, head, current, peers):
    route, gate, target, _ = case_id.split("/")
    baseline, candidate = head[case_id], current[case_id]
    if target != "addressed" or "status" not in baseline or "status" not in candidate:
        return False
    before, after = baseline["side_effects"], candidate["side_effects"]
    changed_models = {
        model for model in before.keys() | after.keys()
        if model not in before or model not in after or before[model] != after[model]
    }
    for model in changed_models:
        action = AUDIT_ADDED_ALLOWLIST.get(model, {}).get((route, gate))
        if action is None:
            return False
        old, new = _audit_rows(before, model), _audit_rows(after, model)
        if old is None or new is None or old["removed"] != new["removed"] or old["added"] - new["added"]:
            return False
        if set(new["added"] - old["added"]) != {json.dumps({"action": action})}:
            return False
        # Peer refusals can drop HEAD effects under an existing rule. Any new
        # audit row on a peer would defeat the addressed-target confinement.
        if any(_peer_has_new_audit(model, head.get(peer), current.get(peer)) for peer in peers if peer != case_id):
            return False
    return bool(changed_models)


def compare(head, current, *, report=print):
    # Include every recorded target, even those whose outcome agrees with HEAD.
    responses_by_input = defaultdict(set)
    effect_free_inputs = defaultdict(lambda: True)
    targets_by_input = defaultdict(list)
    case_ids = head.keys() | current.keys()
    for case_id in case_ids:
        key = _input_variant(case_id)
        targets_by_input[key].append(case_id)
        if (row := current.get(case_id)) is None:
            continue
        responses_by_input[key].add((row.get("status"), row.get("body_bytes")))
        effect_free_inputs[key] &= row.get("side_effects") == {}

    refused = allowed = head_crashes = module_off = audit_added = 0
    for case_id in sorted(case_ids):
        if case_id not in head or case_id not in current:
            report(f"MISSING {case_id}: absent from {'HEAD' if case_id not in head else 'current'}")
            refused += 1
            continue
        baseline, candidate = head[case_id], current[case_id]
        if "harness_error" in baseline or "harness_error" in candidate:
            report(f"ERROR {case_id}: HEAD {baseline.get('harness_error')!r}, current {candidate.get('harness_error')!r}")
            refused += 1
            continue
        fields = [key for key in OUTCOME_FIELDS if baseline.get(key) != candidate.get(key)]
        if not fields:
            continue
        key = _input_variant(case_id)
        if fields == ["side_effects"] and _audit_added(case_id, head, current, targets_by_input[key]):
            report(f"AUDIT_ADDED {case_id}: appended audit on the addressed target [decision 1975]")
            audit_added += 1
            continue
        if effect_free_inputs[key]:
            entry = next((entry for entry in MODULE_OFF_ALLOWLIST
                          if baseline.get("status") in entry.head_statuses
                          and responses_by_input[key] == {entry.response}
                          and any(fnmatchcase(case_id, pattern) for pattern in entry.patterns)), None)
            if entry:
                report(f"MODULE_OFF {case_id}: disabled before use [{entry.evidence}]")
                module_off += 1
                continue
        entry = exception_for(case_id, baseline, candidate, head, current)
        if entry:
            report(f"R4 {case_id}: {entry.reason} [{entry.evidence}]")
            allowed += 1
            continue
        body = candidate.get("body_bytes")
        if (
            "exception" in baseline
            and "status" not in baseline
            and candidate.get("status") == 400
            and effect_free_inputs[key]
            and body in HEAD_CRASH_BODIES
            and responses_by_input[key] == {(400, body)}
        ):
            report(f"HEAD_CRASH {case_id}: HEAD exception became an allowlisted 400 [decision 1965]")
            head_crashes += 1
            continue
        report(f"DIFF {case_id}")
        for field in fields:
            report(f"  {field}: HEAD {baseline.get(field)!r} -> current {candidate.get(field)!r}")
        refused += 1
    report(f"{len(head.keys() & current.keys())} paired cases, {allowed} R4 differences, "
           f"{head_crashes} HEAD_CRASH, {module_off} MODULE_OFF, {audit_added} AUDIT_ADDED, {refused} failures")
    return int(refused > 0)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("head", type=Path)
    parser.add_argument("current", type=Path)
    args = parser.parse_args(argv)
    try:
        return compare(load(args.head), load(args.current))
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

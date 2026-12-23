"""Fingerprints that let an identical stock-transfer retry return the original row."""

import hashlib
import json


def transfer_fingerprints(actor, data, destination_makerspace_id):
    if not (key := data.get("idempotency_key")):
        return "", ""
    payload = {
        "destination_makerspace_id": destination_makerspace_id,
        "source_container_id": data.get("source_container_id"),
        "destination_container_id": data.get("destination_container_id"),
        "reason": data["reason"],
        "lines": [
            {"quantity": 1, "from_status": "", "to_status": "", "notes": "", **line}
            for line in data["lines"]
        ],
    }
    key_hash = hashlib.sha256(f"{actor.pk}:{key}".encode()).hexdigest()
    request_hash = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    return key_hash, request_hash

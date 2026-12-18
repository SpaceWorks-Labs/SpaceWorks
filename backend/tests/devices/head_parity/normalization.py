"""Replace database-assigned IDs while retaining the rest of the recorded wire."""

import json
import re
from collections import Counter


SPACE = "makerspaces.Makerspace"
USER = "accounts.User"
MACHINE = "machines.Machine"
SERVICE_REQUEST = "machines.MachineServiceRequest"
SESSION = "machines.MachineSession"
QR_BATCH = "operations.QrPrintBatch"

# These tables supply identity lookups for projected references.
ID_ONLY_MODELS = (MACHINE, "machines.MachineType", QR_BATCH, "boxes.QrCode", "hardware_requests.HardwareRequest")
ID_FIELDS = {
    "makerspace": SPACE, "makerspace_id": SPACE,
    "member_id": USER, "uploaded_by_id": USER, "processed_by": USER,
    "machine": MACHINE, "machine_id": MACHINE, "machine_type_id": "machines.MachineType",
    "service_request": SERVICE_REQUEST, "service_request_id": SERVICE_REQUEST,
    "session_id": SESSION, "session_id_snapshot": SESSION,
    "batch_id": QR_BATCH, "qr_batch_id": QR_BATCH, "qr_code_id": "boxes.QrCode",
    "evidence_id": "evidence.EvidencePhoto", "loan_id": "hardware_requests.PublicToolLoan",
    "request_id": "hardware_requests.HardwareRequest",
}
OBJECT_KEY_FIELDS = {"object_key", "recording_key"}
OBJECT_SCOPE = re.compile(r"^((?:staging/)?(?:evidence|adapter-artifacts|adapter-recordings)/)([0-9]+)(?=/)")

# Consume entire quoted strings so JSON-shaped text embedded in a string can't
# be mistaken for a field. Replace only the ID token, with its original type.
STRING = rb'"(?:[^"\\]|\\.)*"'
JSON_SCALAR = re.compile(
    rb"(?P<key>" + STRING + rb")(?P<colon>\s*:\s*)(?P<value>" + STRING
    + rb"|-?[0-9]+(?=\s*[,}\]]))|" + STRING
)


def _integer_ids(rows):
    return {row["id"] for row in rows if type(row.get("id")) is int}


def _ordinals(ids):
    # Negative comparison IDs cannot collide with an unmatched positive ID in a response.
    return {pk: -index for index, pk in enumerate(ids, 1)}


class CaseIds:
    def __init__(self, spaces, members, before, after):
        self.ids = {SPACE: _ordinals(spaces), USER: _ordinals(members)}
        for model in before.keys() | after.keys():
            existing = _integer_ids(before.get(model, ()))
            created = _integer_ids(after.get(model, ())) - existing
            if existing or created:
                self.ids[model] = _ordinals(sorted(existing) + sorted(created))

    def _value(self, field, value, model=None):
        if field in OBJECT_KEY_FIELDS and isinstance(value, str):
            return OBJECT_SCOPE.sub(lambda m: m[1] + str(self.ids[SPACE].get(int(m[2]), m[2])), value)
        ids = self.ids.get(model if field == "id" else ID_FIELDS.get(field), {})
        if type(value) is int:
            return ids.get(value, value)
        if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 19:
            number = int(value)
            if str(number) == value and number in ids:
                return str(ids[number])
        return value

    def body(self, body):
        def replace(match):
            if match["key"] is None:
                return match[0]
            key = match["key"][1:-1].decode("utf-8")
            raw = match["value"]
            if key in OBJECT_KEY_FIELDS and raw.startswith(b'"'):
                value = raw[1:-1].decode("utf-8")
            elif key in ID_FIELDS:
                value = raw[1:-1].decode("utf-8") if raw.startswith(b'"') else int(raw)
            else:
                return match[0]
            canonical = self._value(key, value)
            if canonical == value:
                return match[0]
            encoded = str(canonical).encode("utf-8")
            if raw.startswith(b'"'):
                encoded = b'"' + encoded + b'"'
            return match["key"] + match["colon"] + encoded

        return JSON_SCALAR.sub(replace, body)

    def effects(self, snapshot, projections):
        return {
            model: Counter(
                json.dumps({key: self._value(key, value, model) for key, value in row.items()}, sort_keys=True)
                for row in rows
            )
            for model, rows in snapshot.items() if model in projections
        }

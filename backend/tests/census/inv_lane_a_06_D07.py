"""Lane E built-state slot probe, shard part (CEN-AE (A)): own pins, credit and recorder. Importing this never touches the database.

`test_inv_lane_a_08_D07` runs lane C's home/away differential probe (`test_inv_lane_c_02_D07.run_probe`) over the lane A apps: the home
request is built FIRST by the real writers, the foreign value is what the SAME builders bind in the AWAY world. A case is pinned only
if it passed on browser AND native. Pins (kind `lane_a_slots`) are written ONLY by `record`:
`python -m tests.census.inv_lane_a_06_D07 <logs>` (stdlib only) and credited through `SLOT_PAIRS`.
"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).parent
PINS_FILE = HERE / "inv_pins_lane_a_D07.json"
KEY = "lane_a_slots"
SEP = "@@"
APPS = frozenset({"admin_api", "card_designs", "bookings", "inventory", "forms_quiz", "data_export", "member_answers", "encryption", "space_controls"})
# Reviewed result witnesses of list routes whose paged envelope the shared `__nonempty_list__` witness cannot read.
WITNESSES = {"member-quizzes": (200, None, ("count", "results")),
             "public-booking-resource": (200, None, ("public_token", "name", "kind")),
             "admin-quiz-attempts": (200, None, ("count", "results")), "member-quiz-attempts": (200, None, ("attempts_left", "results")),
             # the declared response serializers have no required field (every setting is optional): the settings fields the route always serialises
             "admin-machine-type-job-settings": (200, None, ("accepts_job_requests", "max_open_jobs", "quote_mode")),
             "admin-machine-type-policy": (200, None, ("cert_reminder_days", "reminder_lead_days", "grace_days")),
             # `StaffRoleSerializer.pii_masked` is optional (accounts/pii_presentation.py:138): the row's own always-present fields
             "admin-staff-roles-detail": (200, None, ("id", "status")), "admin-staff-roles-restore": (200, None, ("id", "status")),
             "admin-staff-roles-revoke": (200, None, ("id", "status"))}


def pinned_ids():
    if not PINS_FILE.exists():
        return frozenset()
    return frozenset(json.loads(PINS_FILE.read_text(encoding="utf-8")).get(KEY, ()))


SLOT_PAIRS = {(tuple(parts[:3]), parts[3]) for parts in (entry.split(SEP) for entry in pinned_ids())}

LINE = re.compile(r"^tests/census/test_inv_lane_a_08_D07\.py::\w+\[(?:browser|native)-(.*)\] (PASSED|FAILED|ERROR|XFAIL|XPASS|SKIPPED)")


def record(logs):
    seen = {}
    for log in logs:
        for raw in Path(log).read_text(encoding="utf-8", errors="replace").splitlines():
            match = LINE.match(raw)
            if match:
                seen.setdefault(match[1], []).append(match[2])
    data = json.loads(PINS_FILE.read_text(encoding="utf-8")) if PINS_FILE.exists() else {}
    current = set(data.get(KEY, ()))
    for ident, outcomes in seen.items():
        if len(outcomes) >= 2 and all(outcome == "PASSED" for outcome in outcomes):
            current.add(ident)
        else:
            current.discard(ident)
    data[KEY] = sorted(current)  # the generator recorder owns every other key of this file: keep them
    PINS_FILE.write_text(json.dumps(data, indent=0, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print({KEY: len(current)})


if __name__ == "__main__":
    record(sys.argv[1:])

"""D07 inventory lane A, part 3: slots that select from a code-defined vocabulary, a token or a public slug (decision 1081, item 3).

Such a slot has no foreign OBJECT, so the standard foreign-object probe cannot apply; the owner decision is an executed
"unknown value is refused" probe (`test_inv_lane_a_02_D07`): a typed 4xx and no domain write. This module lists the slots and
keeps their pins in the lane's own file under the kind `lane_vocab` (a kind the shared recorder preserves untouched). Record:

    python -m tests.census.inv_lane_a_03_D07 <log of test_inv_lane_a_02_D07 -vv>

Importing this module never touches the database.
"""
import json
import re
import sys
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).parent
PINS = HERE / "inv_pins_lane_a_D07.json"
KIND = "lane_vocab"
EXPLICIT = "lane_explicit"
HINT = "lane_hint"
ORACLE = "lane_oracle"
SIGNED = "lane_signed"
# Staff routes with no tenant location that a SPACE MANAGER can never be admitted to (platform authority, or a retired writer that
# always refuses): the proof is that the tenant HINT cannot change the typed refusal (test_inv_lane_a_04_D07).
HINT_NAMES = frozenset({
    "admin-platform-dashboard", "admin-platform-email-settings", "admin-platform-payment-settings", "admin-platform-problems",
    "admin-platform-social-auth-settings", "admin-space-pack-profiles", "admin-makerspaces", "admin-user-reset-password",
    "user-restore-access", "user-restrict", "admin-users-space-managers", "admin-users-inventory-managers",
    "admin-users-machine-managers", "admin-users-event-managers", "admin-users-booking-managers", "admin-users-handover"})
RETIRED = frozenset({"admin-event-induction", "admin-event-induction-grant"})
EXPLICIT_NAMES = frozenset({"admin-staff-roles-detail", "admin-staff-roles-revoke", "admin-staff-roles-restore", "admin-staff-unit-scope",
                            "admin-membership-machine-scope", "admin-membership-role-assign", "admin-membership-unit",
                            "admin-email-log-retry", "admin-membership-request-hold", "admin-membership-request-unhold",
                            "admin-membership-request-changes", "admin-notification-destination-rotate-secret",
                            "admin-machine-type-job-settings", "admin-machine-type-policy"}) | RETIRED
LANE_APPS = frozenset({"admin_api", "card_designs", "bookings", "inventory", "forms_quiz", "data_export", "member_answers",
                       "encryption", "space_controls"})
TENANT_SLUGS = frozenset({"makerspace_slug", "space_slug"})
SEP = "@@"


def ident(item):
    from tests.census.inv_pins_D07 import case_id
    return case_id(item[0], item[2])


@lru_cache(maxsize=1)
def vocab_slots():
    """(op, converter, selector) of this lane's open slots whose value is a vocabulary word, a token or a public slug."""
    from tests.census.inv_open_sets_D07 import app_of
    from tests.census.inv_slots_D07 import base_covered, resolve
    from tests.census.inventory_census_D07 import PARAM, operations
    covered = base_covered()  # NOT the pinned credit: a pinned vocab slot must stay in the list that re-proves it
    return tuple((op, conv, name) for op in operations() for conv, name in PARAM.findall(op.path)
                 if app_of(op) in LANE_APPS and conv in {"str", "slug"} and name not in TENANT_SLUGS
                 and (op.key, name) not in covered and resolve(op, conv, name) is None)


@lru_cache(maxsize=1)
def explicit_slots():
    """Eligible slots (a model the code names) whose HOME target must be a row other than the actor's own (builder-made)."""
    from tests.census.inv_slots_D07 import eligible
    return tuple(item for item in eligible() if item[0].bare_name in EXPLICIT_NAMES)


def pinned(kind=KIND):
    return frozenset(json.loads(PINS.read_text(encoding="utf-8")).get(kind, ())) if PINS.exists() else frozenset()


@lru_cache(maxsize=1)
def hint_operations():
    from tests.census.inventory_census_D07 import operations, staff
    return tuple(op for op in operations() if staff(op) and op.bare_name in HINT_NAMES)


def operation_keys():
    """Operation keys of every pinned hint case (credited for obligations 5 and 6)."""
    return {tuple(entry.split(SEP)[:3]) for entry in pinned(HINT)}


def slot_pairs():
    """(operation key, selector) of every pinned case of both kinds: the exact shape of GENERATED_PATH_CASES."""
    entries = pinned(KIND) | pinned(EXPLICIT) | pinned(ORACLE) | pinned(SIGNED)
    return {(tuple(parts[:3]), parts[3]) for parts in (entry.split(SEP) for entry in entries)}


def record(logs):
    files = {"test_inv_lane_a_02_D07.py": KIND, "test_inv_lane_a_03_D07.py": EXPLICIT, "test_inv_lane_a_04_D07.py": HINT, "test_inv_lane_a_05_D07.py": ORACLE, "test_inv_lane_a_06_D07.py": SIGNED, "test_inv_lane_a_07_D07.py": SIGNED}
    line = re.compile(r"^tests/census/(test_inv_lane_a_0[234567]_D07.py)::\w+\[(?:(?:browser|native)-)?(.*)] (PASSED|FAILED|ERROR|XFAIL|XPASS)")
    seen = {}
    for log in logs:
        for raw in Path(log).read_text(encoding="utf-8", errors="replace").splitlines():
            match = line.match(raw)
            if match:
                seen.setdefault((files[match[1]], match[2]), []).append(match[3])
    pins = json.loads(PINS.read_text(encoding="utf-8")) if PINS.exists() else {}
    for kind in files.values():
        pins.setdefault(kind, [])
    for (kind, case), outcomes in seen.items():
        current = set(pins[kind])
        (current.add if all(item == "PASSED" for item in outcomes) and len(outcomes) == (1 if kind == SIGNED else 2) else current.discard)(case)
        pins[kind] = sorted(current)
    PINS.write_text(json.dumps(pins, indent=0, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print({kind: len(pins[kind]) for kind in files.values()})


OPERATION_KEYS = operation_keys()  # exported for `merged_set("OPERATION_KEYS")` (obligations 5 and 6; pinned hint cases only)
SLOT_PAIRS = slot_pairs()  # exported for the guard hook `merged_set("SLOT_PAIRS")` (credits only executed, pinned cases)


if __name__ == "__main__":
    record(sys.argv[1:])

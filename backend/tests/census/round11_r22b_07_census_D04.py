"""Round 22B shard 07 (decisions 627, 760): machine-access / certification notices print the expiry on the SPACE's wall clock.

``notify_access`` / ``notify`` / ``notify_guest`` build the member text "... Expiry: <date and time, zone>." on the space's clock.
A machine access prints it only when given (a revoked one names no end), so that case reads the granted text.
The grant is a stand-in row, the fan-out is captured (it needs the notification catalogue, not the clock), and the printed expiry is
compared with an independent ``zoneinfo`` rendering at the scenario's five local midnights, one microsecond either side - so a UTC
rendering (a different calendar day / hour in every scenario) fails.
"""
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from django.utils.formats import date_format

from tests.census.adapters.d04_callables import callable_case
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")


def _grant(space, at):
    certification = NS(name="Census cert", makerspace=space, machine_type_id=3)
    return NS(pk=1, makerspace=space, expires_at=at, machine_id=None, machine_type_id=3, machine_type=NS(name="Census type"),
              member=NS(), member_id=5, membership=NS(user=NS()), user=NS(), certification_type=certification)


def _capture(patch, module, *versions):
    seen = {}
    patch.setattr(module, "fanout", lambda **given: seen.setdefault("own", given["own"]))
    patch.setattr(module, "local_link", lambda space, kind: "/link")
    patch.setattr(module, "render", lambda *a, **k: {"subject": "s", "text": "t"})
    patch.setattr(module, "content", lambda value: value)
    for name in versions:
        patch.setattr(module, name, lambda grant: "v1")
    return seen


def _expiry_exercise(module_path, call_name, versions, event, *, open_ended=("Expiry: none.", "Expiry: .")):
    """`open_ended`: how the text may end for a grant without an expiry."""
    def exercise(invoke, case, patch):
        from importlib import import_module
        module = import_module(module_path)
        space = NS(name="Census", timezone="America/New_York", pk=1)
        start, end = case.bounds
        for at in (start - EDGE, start, end - EDGE, end, case.now):
            seen = _capture(patch, module, *versions)
            invoke(_grant(space, at), event)
            there = at.astimezone(NY)
            printed = f"Expiry: {date_format(there, 'DATETIME_FORMAT')} {there:%Z}."
            assert printed in seen["own"]["text"], (case.name, at, seen["own"])
        seen = _capture(patch, module, *versions)
        invoke(_grant(space, None), event)
        assert seen["own"]["text"].endswith(open_ended), seen["own"]
    return exercise


_A = "apps.machines.notifications_machine_access"
_C = "apps.machines.notifications_p2_certifications"


def _case(module, name, exercise):
    operation = key("machines." + module, name)
    return operation, callable_case(operation, exercise)


CASES = dict([
    _case("notifications_machine_access", "notify_access", _expiry_exercise(
        _A, "notify_access", ("version",), "granted", open_ended=("was granted.",))),
    _case("notifications_p2_certifications", "notify", _expiry_exercise(_C, "notify", ("version",), "revoked")),
    _case("notifications_p2_certifications", "notify_guest", _expiry_exercise(_C, "notify_guest", ("guest_version",), "revoked")),
])
DATABASE_CASES = set(CASES)  # the safe_adapter wrapper opens a savepoint

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_c_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/machines/notifications_machine_access.py::notify_access",  # no limit left: makerspaces.local_time.clock_text
    "apps/machines/notifications_p2_certifications.py::notify",  # no limit left: makerspaces.local_time.clock_text
    "apps/machines/notifications_p2_certifications.py::notify_guest",  # no limit left: makerspaces.local_time.clock_text
)}
MOVED_DATABASE = set(MOVED_CASES) & set(DATABASE_CASES)
DATABASE_CASES = set(DATABASE_CASES) - set(MOVED_CASES)

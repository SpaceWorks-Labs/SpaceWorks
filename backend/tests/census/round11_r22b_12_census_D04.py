"""Round 22B shard 12 (decisions 627, 760): booking times are printed on the SPACE's wall clock, never the process zone.

Stand-in bookings (no database); the printed text is compared with an independent ``zoneinfo`` rendering of the instant at the five
scenario local midnights, one microsecond either side (so a UTC rendering - a different day / hour / zone name in every scenario - fails).

* ``pass_rendering.pass_values`` / ``confirmation_render.confirmation_png``  ``"%d %b %Y %H:%M %Z"`` of the booking window in the space zone
* ``broadcasts.render_recipient`` / ``broadcasts_personal.personal_content``  the ``booking_start`` / ``booking_end`` placeholders are
                                              ISO text with the space offset (the call overrides the active zone to the space's)
* ``notification_sources.reminder_eligible``  a reminder is still eligible while the booking starts strictly AFTER now
"""
from datetime import timedelta
from importlib import import_module
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from django.utils.formats import date_format

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r22b_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")
HOUR = timedelta(hours=1)


def _instants(case):
    start, end = case.bounds
    return (start - EDGE, start, end - EDGE, end, case.now)


def _booking(at):
    space = NS(name="Census room", location="Bay 1", makerspace=NS(timezone="America/New_York"))
    return NS(pk=11, name="Census", space=space, starts_at=at, ends_at=at + HOUR, status="confirmed")


def _window(at):
    return tuple(value.astimezone(NY).strftime("%d %b %Y %H:%M %Z") for value in (at, at + HOUR))


def pass_values(invoke, case, patch):
    for at in _instants(case):
        assert invoke(_booking(at))["booking_window"] == " - ".join(_window(at)), (case.name, at)


def confirmation_png(invoke, case, patch):
    module = import_module("apps.bookings.confirmation_render")
    seen = {}
    patch.setattr(module, "qr_value", lambda booking: "qr")
    patch.setattr(module, "render_confirmation_png", lambda **given: seen.setdefault("lines", given["lines"]))
    for at in _instants(case):
        seen.clear()
        invoke(_booking(at))
        assert tuple(seen["lines"][:2]) == _window(at), (case.name, at)


class _Rows:
    def __init__(self, row):
        self.row = row

    def filter(self, **given):
        return self

    def order_by(self, *given):
        return self

    def first(self):
        return self.row

    def exists(self):
        return True


def _recipient(module_path):
    def exercise(invoke, case, patch):
        module = import_module(module_path)
        broadcasts = import_module("apps.bookings.broadcasts")
        seen = {}
        account = NS(pk=4, username="census", email="c@example.test", get_full_name=lambda: "Census Member")
        patch.setattr(module, "render", lambda subject, body, context: seen.setdefault("context", context) and
                      {"subject": "s", "text_body": "t", "html_body": ""})
        patch.setattr(module, "member_area_url", lambda space: "/member")
        patch.setattr(module, "local_link", lambda *a, **k: "/link", raising=False)
        patch.setattr(broadcasts, "recipient_account", lambda *a, **k: account)
        for at in _instants(case):
            seen.clear()
            patch.setattr(broadcasts, "bookings", lambda campaign, row=_booking(at): _Rows(row))
            campaign = NS(subject="s", body="b", makerspace=NS(timezone="America/New_York"), space=NS(name="Census room"))
            invoke(campaign, account)
            start, end = at.astimezone(NY), (at + HOUR).astimezone(NY)
            assert seen["context"]["booking_start"] == f"{date_format(start, 'DATETIME_FORMAT')} {start:%Z}", (case.name, at)
            assert seen["context"]["booking_end"] == f"{date_format(end, 'DATETIME_FORMAT')} {end:%Z}", (case.name, at)
    return exercise


def reminder_eligible(invoke, case, patch):
    from apps.bookings import notification_sources as module, notifications
    from apps.bookings import communication_recipients
    from apps.makerspaces import reminder_policy
    end = case.bounds[1]
    patch.setattr(notifications, "_effective_toggle", lambda row: True)
    patch.setattr(reminder_policy, "reminder_offsets", lambda space, kind: (3600,))
    patch.setattr(communication_recipients, "notification_account", lambda *a, **k: object())
    envelope = NS(audience="requester", recipient_id=5, context={"offset_seconds": 3600, "booking_id": 11})
    row = NS(pk=11, member_id=5, status="confirmed", starts_at=end, space=NS(makerspace=NS()))
    patch.setattr(module, "_booking", lambda given: row)
    for now, want in ((end - EDGE, True), (end, False), (end + EDGE, False)):
        freeze(patch, now)
        assert invoke(envelope) is want, (case.name, now)
    freeze(patch, end - EDGE)
    row.status = "cancelled"
    assert invoke(envelope) is False


def _case(module, name, exercise):
    operation = key("bookings." + module, name)
    return operation, callable_case(operation, exercise)


CASES = dict([
    _case("pass_rendering", "pass_values", pass_values),
    _case("confirmation_render", "confirmation_png", confirmation_png),
    _case("broadcasts", "render_recipient", _recipient("apps.bookings.broadcasts")),
    _case("broadcasts_personal", "personal_content", _recipient("apps.bookings.broadcasts_personal")),
    _case("notification_sources", "reminder_eligible", reminder_eligible),
])

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/bookings/broadcasts.py::render_recipient",  # makerspaces.local_time.in_zone
    "apps/bookings/broadcasts_personal.py::personal_content",  # makerspaces.local_time.in_zone
)}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)

"""Round 16 shard 11 (decisions 760, 898): event calendar / badge rendering and the short-link local day.

* ``short_links.record_visit``  a visit is counted on the SPACE's local day: one microsecond before local midnight it lands on the scenario day, at local midnight on the next day
* ``services_badges._field_values``  the badge "When" line is the event start in the EVENT's own zone (an independent zoneinfo oracle), around local midnight and the DST jumps
* ``calendar_alarms.add_member_alarms``  one DISPLAY alarm per configured lead, each ``-lead`` elapsed hours before the start (a fixed elapsed offset, the same in every scenario)
* ``services_calendar._add_vtimezone``  the feed carries the series' own VTIMEZONE with both observances anchored within a year of the series start and a transition horizon of about 50 years
"""
import re
from datetime import timedelta
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_op_world_census_D04 import freeze_clock
from tests.census.round11_r5_world_census_D04 import make, tenants
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")
HOUR = timedelta(hours=1)


def record_visit(invoke, case, patch):
    from apps.events import short_links
    from apps.events.models_short_links import EventShortLinkVisitDay
    start, end = case.bounds
    own = tenants(mk_world(case))[0]
    event = make("apps.events.models.Event", "starts_at", status="published", ends_at=lambda t, v: v + HOUR)(own, end + 30 * timedelta(days=1))
    patch.setattr(short_links, "is_person_visit", lambda request: True)
    for at, day in ((start, case.date), (end - EDGE, case.date), (end, case.date + timedelta(days=1))):
        freeze_clock(patch, at)
        assert invoke(event, NS(headers={})) is True, (case.name, at)
        assert EventShortLinkVisitDay.objects.filter(event=event, day=day).exists(), (case.name, at, day)
    assert EventShortLinkVisitDay.objects.get(event=event, day=case.date).count == 2, case.name
    assert EventShortLinkVisitDay.objects.get(event=event, day=case.date + timedelta(days=1)).count == 1, case.name


def field_values(invoke, case, patch):
    start, end = case.bounds
    for instant in (start - EDGE, start, end - EDGE, end):
        event = NS(custom_form=[], starts_at=instant, timezone_name="America/New_York", title="Census", location="Hall")
        registration = NS(pk=5, name="Guest", email="g@example.test", phone="1", custom_answers=None)
        got = dict(invoke(event, registration, ["date_time", "name"]))
        assert got["When"] == instant.astimezone(NY).strftime("%d %b %Y, %H:%M"), (case.name, instant)
        assert got["Name"] == "Guest", case.name


class _Component:
    def __init__(self):
        self.alarms = []

    def add_component(self, alarm):
        self.alarms.append(alarm)


def member_alarms(invoke, case, patch):
    component = _Component()
    invoke(component, NS(event_reminder_lead_hours=[24, 1]), "Census event")
    triggers = sorted(alarm["trigger"].dt for alarm in component.alarms)
    assert triggers == [timedelta(hours=-24), timedelta(hours=-1)], case.name
    assert {str(alarm["action"]) for alarm in component.alarms} == {"DISPLAY"}, case.name


def vtimezone(invoke, case, patch):
    from icalendar import Calendar
    calendar = Calendar()
    invoke(calendar, NS(dtstart_local_date=case.date, recurrence_timezone="America/New_York"))
    zone = calendar.walk("VTIMEZONE")[0]
    assert str(zone["TZID"]) == "America/New_York", case.name
    kinds = {component.name for component in zone.subcomponents}
    assert {"DAYLIGHT", "STANDARD"} <= kinds, (case.name, kinds)
    onsets = [component["DTSTART"].dt for component in zone.subcomponents]
    assert all(case.date - timedelta(days=366) <= onset.date() <= case.date + timedelta(days=366) for onset in onsets), (case.name, onsets)
    text = zone.to_ical().decode()
    horizon = max(int(year) for year in re.findall(r"(20[0-9]{2})[01][0-9][0-3][0-9]T", text))
    assert "RRULE" in text or horizon >= case.date.year + 45, (case.name, horizon)  # the transitions run past the materialised occurrences


CASES = {
    key("events.short_links", "record_visit"): callable_case(key("events.short_links", "record_visit"), record_visit),
    key("events.services_badges", "_field_values"): callable_case(key("events.services_badges", "_field_values"), field_values),
    key("events.calendar_alarms", "add_member_alarms"): callable_case(key("events.calendar_alarms", "add_member_alarms"), member_alarms),
    key("events.services_calendar", "_add_vtimezone"): callable_case(key("events.services_calendar", "_add_vtimezone"), vtimezone),
}
DATABASE_CASES = {key("events.short_links", "record_visit")}

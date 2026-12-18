"""Round 15 lane A shard 08 (decisions 760, 898): calendar change stamps - an absolute instant, never a calendar day.

``calendar_event_changed`` / ``calendar_registration_changed`` / ``calendar_series_changed`` bump the iCalendar SEQUENCE by exactly one and stamp ``calendar_updated_at`` with the ``now`` handed in
(microsecond exact, one microsecond before / at / after the New York midnight of the scenario day, so no UTC-day or local-day truncation can hide in the stamp). The invite fan-out of an event change
is a recorder: it is a notification side effect, not a clock.
"""
from unittest import mock

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r5_world_census_D04 import make, tenants
from tests.census.round11_r8_world_census_D04 import new_user
from tests.census.scenarios_census_D04 import EDGE, key


def _stamped(build):
    def exercise(invoke, case, patch):
        end = case.bounds[1]
        own = tenants(mk_world(case))[0]
        subject = build(own, end)
        before = subject.calendar_sequence
        for step, at in enumerate((end - EDGE, end, end + EDGE), start=1):
            with mock.patch("apps.events.registration_invites.event_changed"):
                got = invoke(subject, now=at)
            assert got.calendar_updated_at == at and got.calendar_sequence == before + step, (case.name, at)
    return exercise


def _event(tenant, value):
    from datetime import timedelta
    return make("apps.events.models.Event", "ends_at", status="published", starts_at=lambda t, v: v - timedelta(hours=1))(tenant, value)


def _registration(tenant, value):
    from apps.events.models import EventRegistration
    return fill(EventRegistration, tenant.ctx, event=_event(tenant, value), member=new_user("r15a"), status="registered")


def _series(tenant, value):
    from apps.events.models import EventSeries
    return fill(EventSeries, tenant.ctx, makerspace=tenant.space, duration_minutes=60)


_C = "events.services_calendar"
CASES = {
    key(_C, "calendar_event_changed"): callable_case(key(_C, "calendar_event_changed"), _stamped(_event)),
    key(_C, "calendar_registration_changed"): callable_case(key(_C, "calendar_registration_changed"), _stamped(_registration)),
    key(_C, "calendar_series_changed"): callable_case(key(_C, "calendar_series_changed"), _stamped(_series)),
}
DATABASE_CASES = set(CASES)

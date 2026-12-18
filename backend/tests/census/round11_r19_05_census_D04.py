"""Round 19 shard 05 (decisions 627, 760): events - registration-open serializers and the recurrence engine, built in a NON-UTC space.

* ``PublicEventSerializer`` / ``EventAdminSerializer`` / ``CollaborativeEventSerializer`` ``.get_registration_open``  open while ``now < ends_at`` (STRICT: the instant the event
  ends it is closed) and, when a cutoff exists, ``now < cutoff`` (STRICT); the cutoff is a stored instant or ``starts_at - lead minutes`` (an ELAPSED lead, not a local day)
* ``services_recurrence.validate_series_recurrence``  the first 49 occurrences must span at least ``MIN_EXTENSION_BUFFER`` (1 h, ELAPSED): a 74 s step is refused, 75 s is accepted
"""
from datetime import time, timedelta
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r18_world_census_D04 import day_of
from tests.census.round11_r19_world_census_D04 import DAY, make, refetched, stored
from tests.census.scenarios_census_D04 import key

_EVENT = "apps.events.models.Event"
_SERIALIZERS = (("serializers_public", "PublicEventSerializer"), ("serializers_event_details", "EventAdminSerializer"),
                ("serializers_collaborators", "CollaborativeEventSerializer"))


def _published(**extra):
    return refetched(make(_EVENT, "ends_at", status="published", starts_at=lambda tenant, value: value - 2 * DAY, **extra))


def _open_call(invoke, tenant, at, row):
    return invoke(type("S", (), {})(), row)


def _after(**updates):
    """An event whose registration cutoff is the probe instant ``value`` while the event itself keeps running (``updates(value)`` -> columns)."""
    def maker(tenant, value):
        from apps.events.models import Event
        row = _published()(tenant, value + 30 * DAY)
        Event.objects.filter(pk=row.pk).update(**{name: given(value) for name, given in updates.items()})
        row.refresh_from_db()
        return row
    return maker


def _series(**values):
    base = dict(recurrence_rule="FREQ=DAILY", dtstart_local_date=None, dtstart_local_time=time(2, 30), recurrence_timezone="America/New_York",
                duration_minutes=60, revision=1)
    return NS(**{**base, **values})


def validate_recurrence(invoke, case, patch):
    from rest_framework.serializers import ValidationError
    day = day_of(case)
    for step, ok in ((75, True), (74, False)):  # 48 gaps of ``step`` seconds: exactly 1 h is allowed, one second less is too dense
        series = _series(recurrence_rule=f"FREQ=SECONDLY;INTERVAL={step}", dtstart_local_date=day, dtstart_local_time=time(0, 0))
        try:
            assert invoke(series).startswith("FREQ=SECONDLY"), case.name
            got = True
        except ValidationError:
            got = False
        assert got is ok, (case.name, step)
    assert invoke(_series(dtstart_local_date=day)) == "FREQ=DAILY", case.name


_R = "events.services_recurrence"
CASES = {
    key(_R, "validate_series_recurrence"): callable_case(key(_R, "validate_series_recurrence"), validate_recurrence),
}
_STORED = _after(registration_cutoff_at=lambda value: value)  # a stored cutoff instant
_LEAD = _after(starts_at=lambda value: value + timedelta(minutes=90), ends_at=lambda value: value + 2 * DAY, registration_cutoff_lead_minutes=lambda value: 90)
for _module, _owner in _SERIALIZERS:
    _operation = key(f"events.{_module}", f"{_owner}.get_registration_open")
    _checks = ((_published(), "live_gt", timedelta()), (_STORED, "live_gt", timedelta()), (_LEAD, "live_gt", timedelta()))
    CASES[_operation] = stored(_operation, _checks, _open_call, scoped=False, flag=True)
DATABASE_CASES = {name for name in CASES if "get_registration_open" in name}

"""Round 28 shard 04 (decisions 627, 760): event website pages on ``tests/events/website_helpers`` (real released series page, real revision snapshot), New York space.

* ``website_adapter.published_page``                    a card shows its released page only while ``event.ends_at >= now`` (inclusive at the end); the switch lookup is the one double
* ``website_projection.project_page`` / ``website_revision_projection.project_revision``  an occurrence inherits the series page shifted by the ELAPSED offset between its start and the
                                                       series anchor (23 / 25 h across a DST change, never a calendar day); effective times add the session delay in minutes
* ``website_validation.validate_owner_window``          inherited sessions must fit the occurrence window: an offset that equals the window length fits, one microsecond more is refused
"""
from datetime import datetime, time, timedelta, timezone as dt_timezone
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from rest_framework.exceptions import ValidationError as ApiValidationError
from django.core.exceptions import ValidationError

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")
_E = "events."
MIN = timedelta(minutes=1)


def published_page(invoke, case, patch):
    end = case.bounds[1]
    patch.setattr("apps.events.website_adapter.website_enabled", lambda event, module: True)
    page = NS(released=True, published_revision_id=1)
    event = NS(website_page=page, series_id=None, makerspace=NS(public_site_enabled=True), is_public=True, status="published", ends_at=end)
    for at, shown in zip((end - EDGE, end, end + EDGE), (True, True, False), strict=True):
        freeze(patch, at)
        assert (invoke(event) is page) is shown, (case.name, at)
    freeze(patch, end - EDGE)
    for attr, value in (("is_public", False), ("status", "cancelled")):
        assert invoke(NS(**{**event.__dict__, attr: value})) is None, attr


def _world(case, patch):
    from apps.events.models import Event, EventSeries
    from apps.events.models_website import EventPage
    from apps.makerspaces.models import Makerspace
    from tests.events.website_helpers import make_page, make_session, remove_page, website_fixture
    space, actor, event, own, _ = website_fixture()
    Makerspace.objects.filter(pk=space.pk).update(timezone="America/New_York")
    remove_page(own)
    first = datetime.combine(case.date, time(10), tzinfo=NY).astimezone(dt_timezone.utc)
    later = datetime.combine(case.date + timedelta(days=1), time(10), tzinfo=NY).astimezone(dt_timezone.utc)
    series = EventSeries.objects.create(makerspace=space, title="Series", recurrence_timezone="America/New_York", dtstart_local_date=case.date, dtstart_local_time=time(10),
                                        recurrence_rule="FREQ=DAILY;COUNT=2", duration_minutes=120, registration_audience="accounts", status="published")
    Event.objects.filter(pk=event.pk).update(series=series, series_revision=1, series_occurrence_key=f"1:{case.date:%Y%m%d}T100000", starts_at=later, ends_at=later + timedelta(hours=2))
    event.refresh_from_db()
    page = make_page(makerspace=space, series=series, released=True)
    make_session(page=page, slug="talk", title="Talk", visibility="published", starts_at=first, ends_at=first + 30 * MIN, delay_minutes=15)
    page = EventPage.objects.get(pk=page.pk)
    return event, page, first, later


def project_page(invoke, case, patch):
    event, page, first, later = _world(case, patch)
    got = invoke(event, page, public=False, snapshot=False)["sessions"][0]
    shift = later - first  # elapsed: 24 h, or 23 / 25 h when the local days differ
    assert (got["starts_at"], got["ends_at"]) == (first + shift, first + shift + 30 * MIN), case.name
    assert got["effective_starts_at"] == first + shift + 15 * MIN, case.name
    assert invoke(event, None)["sessions"] == [] and invoke(event, None)["released"] is False


def project_revision(invoke, case, patch):
    event, page, first, later = _world(case, patch)
    got = invoke(event, page)["sessions"][0]
    shift = later - first
    assert (got["starts_at"], got["ends_at"]) == (first + shift, first + shift + 30 * MIN), case.name
    assert got["effective_ends_at"] == first + shift + 45 * MIN, case.name


def validate_window(invoke, case, patch):
    event, page, first, later = _world(case, patch)
    for length, fits in ((30 * MIN, True), (30 * MIN - EDGE, False), (3 * 30 * MIN, True)):
        event.starts_at, event.ends_at = later, later + length
        try:
            invoke(event)
            ok = True
        except (ValidationError, ApiValidationError):
            ok = False
        assert ok is fits, (case.name, length)


def _k(module, name):
    return key(_E + module, name)


_ROWS = (("website_adapter", "published_page", published_page), ("website_projection", "project_page", project_page),
         ("website_revision_projection", "project_revision", project_revision), ("website_validation", "validate_owner_window", validate_window))
CASES = {_k(m, n): callable_case(_k(m, n), fn) for m, n, fn in _ROWS}
DATABASE_CASES = {_k(m, n) for m, n, _ in _ROWS if n != "published_page"}

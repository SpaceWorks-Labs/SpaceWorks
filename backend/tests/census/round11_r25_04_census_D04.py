"""Round 25 shard 04 (decisions 627, 760): recurring event SERIES, New York space, real services, real persisted series / occurrences.

The occurrence window is ``[now - duration, now + horizon]`` and an occurrence that ends exactly at the clock is still in it (``ends_at >= now``), so a daily 10:00-11:00 series is probed one tick before / at / after
the occurrence END (``materialize`` rows) and one tick around its START (``update_series`` template propagation: ``starts_at >= effective_from``). Every function runs through the real ``_materialize_locked`` /
``Event`` rows; only the clock is frozen.

* ``services_series_templates.create_series / extend_series`` + ``tasks.extend_published_series``  an occurrence is generated iff ``end >= now``
* ``services_series_lifecycle.publish_series / cancel_series``  only occurrences with ``ends_at >= now`` are published / cancelled
* ``services_series_update.update_series``                       a template edit reaches occurrences with ``starts_at >= now`` only, and re-materializes with the same window
"""
from datetime import datetime, time, timedelta, timezone as dt_timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

DAY, HOUR = timedelta(days=1), timedelta(hours=1)
_E = "events."


def _clock(scenario):
    start = datetime.combine(scenario.date, time(10), tzinfo=ZoneInfo("America/New_York")).astimezone(dt_timezone.utc)
    return start, start + HOUR


def _world():
    from apps.makerspaces.models import DEFAULT_ENABLED_MODULES, Makerspace
    from tests.account_split.sweep_g2_helpers import staff_user
    slug = "r25-series-" + uuid4().hex[:8]
    space = Makerspace.objects.create(name=slug, slug=slug, enabled_modules=sorted({*DEFAULT_ENABLED_MODULES, "events"}), timezone="America/New_York")
    return space, staff_user(space, "m" + uuid4().hex[:10])


def _create(scenario, patch, space, actor, *, at=None):
    from apps.events import services_series
    start, _ = _clock(scenario)
    freeze(patch, at or start - 3 * DAY)
    series, created = services_series.create_series(makerspace=space, actor=actor, title="R25 " + uuid4().hex[:6], recurrence_timezone="America/New_York",
                                                    dtstart_local_date=scenario.date, dtstart_local_time=time(10), recurrence_rule="FREQ=DAILY;COUNT=1",
                                                    duration_minutes=60)
    assert [event.starts_at for event in created] == [start], scenario.name
    return series, created[0]


def _bare(scenario, patch, space, actor):
    from apps.events.models import Event
    series, _ = _create(scenario, patch, space, actor)
    Event.objects.filter(series=series).delete()  # a series whose occurrence is not (yet) generated
    return series


def _probes(scenario):
    _, end = _clock(scenario)
    return zip((end - EDGE, end, end + EDGE), (True, True, False), strict=True)


def create(scenario, patch):
    from apps.events import services_series
    space, actor = _world()
    start, _ = _clock(scenario)
    for at, made in _probes(scenario):
        freeze(patch, at)
        series, created = services_series.create_series(makerspace=space, actor=actor, title="R25 " + uuid4().hex[:6], recurrence_timezone="America/New_York",
                                                        dtstart_local_date=scenario.date, dtstart_local_time=time(10), recurrence_rule="FREQ=DAILY;COUNT=1",
                                                        duration_minutes=60)
        assert [event.starts_at for event in created] == ([start] if made else []), (scenario.name, at)


def extend(scenario, patch):
    from apps.events import services_series_templates
    space, actor = _world()
    start, _ = _clock(scenario)
    for at, made in _probes(scenario):
        series = _bare(scenario, patch, space, actor)
        freeze(patch, at)
        _, created = services_series_templates.extend_series(series, actor=actor)
        assert [event.starts_at for event in created] == ([start] if made else []), (scenario.name, at)


def extend_task(scenario, patch):
    from apps.events.models import Event, EventSeries
    from apps.events.tasks import extend_published_series
    space, actor = _world()
    start, _ = _clock(scenario)
    for at, made in _probes(scenario):
        series = _bare(scenario, patch, space, actor)
        EventSeries.objects.filter(pk=series.pk).update(status="published")
        freeze(patch, at)
        extend_published_series()
        assert list(Event.objects.filter(series=series).values_list("starts_at", flat=True)) == ([start] if made else []), (scenario.name, at)
        EventSeries.objects.filter(pk=series.pk).update(status="cancelled")


def publish(scenario, patch):
    from apps.events.models import Event
    from apps.events.services_series_lifecycle import publish_series
    space, actor = _world()
    for at, published in _probes(scenario):
        series, event = _create(scenario, patch, space, actor)
        freeze(patch, at)
        _, count = publish_series(series, actor=actor)
        assert count == int(published), (scenario.name, at)
        assert Event.objects.get(pk=event.pk).status == ("published" if published else "draft"), (scenario.name, at)


def cancel(scenario, patch):
    from apps.events.models import Event
    from apps.events.services_series_lifecycle import cancel_series, publish_series
    space, actor = _world()
    for at, cancelled in _probes(scenario):
        series, event = _create(scenario, patch, space, actor)
        publish_series(series, actor=actor)
        freeze(patch, at)
        _, count = cancel_series(series, actor=actor)
        assert count == int(cancelled), (scenario.name, at)
        assert Event.objects.get(pk=event.pk).status == ("cancelled" if cancelled else "published"), (scenario.name, at)


def update(scenario, patch):
    from apps.events.models import Event
    from apps.events.services_series_update import update_series
    space, actor = _world()
    start, end = _clock(scenario)
    for at, applied in zip((start - EDGE, start, start + EDGE), (True, True, False), strict=True):
        series, event = _create(scenario, patch, space, actor)
        freeze(patch, at)
        title = "Edited " + uuid4().hex[:6]
        update_series(series, actor=actor, title=title)
        assert (Event.objects.get(pk=event.pk).title == title) is applied, (scenario.name, at)
    for at, made in _probes(scenario):  # the same call re-materializes under the occurrence window
        series = _bare(scenario, patch, space, actor)
        freeze(patch, at)
        _, created, _ = update_series(series, actor=actor, title="Again " + uuid4().hex[:6])
        assert [row.starts_at for row in created] == ([start] if made else []), (scenario.name, at)


CASES = {
    key(_E + "services_series_templates", "create_series"): create,
    key(_E + "services_series_templates", "extend_series"): extend,
    key(_E + "tasks", "extend_published_series"): extend_task,
    key(_E + "services_series_lifecycle", "publish_series"): publish,
    key(_E + "services_series_lifecycle", "cancel_series"): cancel,
    key(_E + "services_series_update", "update_series"): update,
}
DATABASE_CASES = set(CASES)

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/events/tasks.py::extend_published_series",  # events.tasks._extend_series
)}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)

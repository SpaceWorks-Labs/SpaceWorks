"""Round 28 shard 11 (decisions 627, 760): event edits and series collaboration on the ``tests/events`` helpers (real ``update_event``, real series / occurrences), New York space.

* ``services_event_details.update_event``       reviving an ENDED published event by moving its end forward takes one event quota slot exactly when ``old_ends_at < now <= new_ends_at``
                                                (an event ending AT the clock is not ended yet; a new end AT the clock still revives)
* ``services_series_collaboration._project``    an accepted series collaborator is projected onto occurrences that have not ended (``ends_at >= now``, inclusive at the end)
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r25_04_census_D04 import _create, _world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)
_E = "events."


def update_event(invoke, case, patch):
    from apps.events.models import Event
    from apps.makerspaces import limits
    from apps.makerspaces.models import Makerspace
    from tests.events.collab_helpers import make_staff
    from tests.events.ticketing_helpers import event_space, open_event
    end = case.bounds[1]
    space = event_space("upd-" + uuid4().hex[:6])
    Makerspace.objects.filter(pk=space.pk).update(timezone="America/New_York")
    space.refresh_from_db()
    staff, event, asked = make_staff(space), open_event(space), []
    patch.setattr(limits, "check_quota", lambda *args, **kwargs: asked.append(args[1]))
    for old, new, wanted in ((end, end + DAY, (False, False, True)), (end - DAY, end, (True, True, False))):
        for at, revived in zip((end - EDGE, end, end + EDGE), wanted, strict=True):
            Event.objects.filter(pk=event.pk).update(starts_at=end - 5 * DAY, ends_at=old, status="published")
            del asked[:]
            freeze(patch, at)
            invoke(Event.objects.get(pk=event.pk), actor=staff, ends_at=new)
            assert asked == (["events"] if revived else []), (case.name, old, at, asked)
            assert Event.objects.get(pk=event.pk).ends_at == new


def project(invoke, case, patch):
    from apps.events.models import EventCollaborator
    from apps.events.models_series import EventSeriesCollaborator
    from apps.makerspaces.models import Makerspace
    space, actor = _world()
    guest_slug = "r28-guest-" + uuid4().hex[:8]
    guest = Makerspace.objects.create(name=guest_slug, slug=guest_slug)
    for offset, projected in ((-EDGE, True), (timedelta(0), True), (EDGE, False)):
        series, event = _create(case, patch, space, actor)
        source = EventSeriesCollaborator.objects.create(series=series, makerspace=guest, status="accepted", invited_by=actor, responded_by=actor)
        freeze(patch, event.ends_at + offset)
        invoke(source)
        assert EventCollaborator.objects.filter(event=event, makerspace=guest, source_series_collaboration=source).exists() is projected, (case.name, offset)


def _k(module, name):
    return key(_E + module, name)


CASES = {
    _k("services_event_details", "update_event"): callable_case(_k("services_event_details", "update_event"), update_event),
    _k("services_series_collaboration", "_project"): callable_case(_k("services_series_collaboration", "_project"), project),
}
DATABASE_CASES = set(CASES)

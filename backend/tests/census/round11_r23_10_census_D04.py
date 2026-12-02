"""Round 23 shard 10 (decisions 627, 760): asset retention anchors and volunteer-hour import on the CX world (``round11_r23_world_cx.cx_world``), New York space.

* ``submissions.retention.anchor_locked``  the retention deadline is ``anchor + 365`` ELAPSED days (retention, not a tenant calendar day), the earlier of an existing schedule and the new one,
                                           and a results anchor is never moved again
* ``volunteer_hours_adapter.import_verified_hours``  the imported entry's ``worked_on`` is the SPACE-local calendar day of the shift start (22:00 local is that day, not the next UTC day)
"""
from datetime import timedelta

from tests.census.round11_r23_world_cx_census_D04 import DAY, cx_world, freeze
from tests.census.scenarios_census_D04 import key


def anchor(scenario, patch):
    from apps.events.submissions.models_assets import EventAssetUsage
    from apps.events.submissions.retention import anchor_locked
    with cx_world(scenario, patch) as w:
        usage = EventAssetUsage.objects.create(event=w.event)
        first = anchor_locked(event=w.event, usage=usage, actor=None, kind="fallback", at=w.end)
        assert first == w.end + timedelta(days=365), (scenario.name, first)
        later = w.end + 100 * DAY
        got = anchor_locked(event=w.event, usage=usage, actor=None, kind="results", at=later)
        assert got == w.end + timedelta(days=365), (scenario.name, "an earlier schedule is never extended", got)
        assert anchor_locked(event=w.event, usage=usage, actor=None, kind="results", at=later + DAY) == got, (scenario.name, "results anchor is final")
        usage.refresh_from_db()
        assert usage.first_results_published_at == later, scenario.name
    with cx_world(scenario, patch) as w:
        usage = EventAssetUsage.objects.create(event=w.event)
        got = anchor_locked(event=w.event, usage=usage, actor=None, kind="results", at=w.end)
        assert (got, usage.retention_anchor_kind) == (w.end + timedelta(days=365), "results"), (scenario.name, got)


def import_hours(scenario, patch):
    from apps.events.contributions.models_shifts import EventContributionHours
    from django.apps import apps
    from apps.events.volunteer_hours_adapter import import_verified_hours
    from apps.makerspaces.models import VolunteerHourEntry
    with cx_world(scenario, patch) as w:
        patch.setattr("apps.events.volunteer_hours_adapter.volunteer_on", lambda makerspace: True)
        shift, signup = w.rows["shift"], w.rows["signup"]
        EventContributionHours.objects.create(event=w.event, makerspace=w.space, signup=signup, minutes=60, state="verified")
        for starts, local_day in ((w.end - timedelta(hours=2), scenario.date), (w.end + timedelta(hours=1), scenario.date + DAY)):
            apps.get_model("events", "EventShift").objects.filter(pk=shift.pk).update(starts_at=starts, ends_at=starts + timedelta(hours=2), signup_deadline=starts)
            VolunteerHourEntry.objects.filter(makerspace=w.space).delete()
            freeze(patch, w.end)
            assert import_verified_hours(w.actor, w.space) == 1, (scenario.name, starts)
            entry = VolunteerHourEntry.objects.get(makerspace=w.space)
            assert entry.worked_on == local_day, (scenario.name, starts, entry.worked_on)


CASES = {
    key("events.submissions.retention", "anchor_locked"): anchor,
    key("events.volunteer_hours_adapter", "import_verified_hours"): import_hours,
}
DATABASE_CASES = set(CASES)

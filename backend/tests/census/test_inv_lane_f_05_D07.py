"""Slot probe for member-programme routes whose HOME state needs a clock the shared event does not have (obligation 1).

The shared D07 home event starts tomorrow. A member's duty check-in/out stamps `now` and the writer only accepts a time inside the
shift's window plus its grace (contributions/attendance_workflow.py:42), so with the shift at `event.starts_at` the home command is
refused `invalid_interval` and the slot probe cannot admit it. The state below is the one D02's duty world reaches (d02_contribution_world
comment): the event starts in 30 minutes, so the shift still accepts its signup (deadline = start - 1 minute) and its 60-minute grace
covers `now`. Everything else is built by the real writers inside the shared probe; this file only moves the event's start, then runs the
shared probe body unchanged. Pins: `python -m tests.census.inv_lane_f_01_D07 <-vv log>` (key `lane_f_slots`).
"""
from datetime import timedelta

import pytest
from django.utils import timezone

from tests.census.defects_census_D07 import object_marks
from tests.census.inv_lane_f_01_D07 import SLOT_KEY, pinned_ids
from tests.census.inv_open_sets_D07 import app_of
from tests.census.inv_pins_D07 import qualifying
from tests.census.inv_slots_D07 import eligible
from tests.census.test_inv_slots_D07 import ident, test_generated_slot_has_real_foreign_and_missing_probes as probe
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_events]

NEAR_EVENT = {"events-programme-member-shift-signup-check-in", "events-programme-member-shift-signup-check-out"}


@pytest.fixture(autouse=True)
def no_channel_usage_flush(monkeypatch):
    monkeypatch.setattr("apps.accounts.channel_usage._buffer", lambda *args, **kwargs: None)


def cases():
    keep = None if qualifying(app="events") else pinned_ids(SLOT_KEY)
    return [pytest.param(*item, id=ident(item), marks=[*object_marks(item[0], item[2]), pytest.mark.inv_events])
            for item in eligible() if item[0].bare_name in NEAR_EVENT and (keep is None or ident(item) in keep)]


@pytest.mark.parametrize("op,converter,selector,model,kind", cases())
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_near_event_slot_has_real_foreign_and_missing_probes(op, converter, selector, model, kind, transport, object_world, settings):
    from apps.events.models import Event
    now = timezone.now()
    Event.objects.filter(makerspace__in=[object_world.home, object_world.away]).update(
        starts_at=now + timedelta(minutes=30), ends_at=now + timedelta(hours=4))
    probe(op, converter, selector, model, kind, transport, object_world, settings)

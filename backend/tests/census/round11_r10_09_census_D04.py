"""Round 11 round-10 shard 09 (decision 832): event time gates on ONE event world (``round11_r7_world.event``), via ``liveness``.

The stored instant sits at the scenario day's end in New York; the clock probes ``end - 1us``, ``end`` and ``end + 1us``:

* ``checkin_lists.undo``       a collection can be undone while ``now - scanned_at <= 60 s`` (``live_gte`` with a 60 s lag)
* ``services_feedback.open_survey``  feedback opens once ``now >= event.ends_at`` (``due_lte``: refused strictly before the end)
"""
from datetime import timedelta
from rest_framework.exceptions import APIException

from tests.census.round11_mk_world_census_D04 import fill, stamp
from tests.census.round11_r7_world_census_D04 import event
from tests.census.round11_r8_world_census_D04 import ZERO, liveness
from tests.census.scenarios_census_D04 import key


def _scan(tenant, value):
    from apps.events.models import EventCheckInList, EventCheckInListScan
    parent = event(tenant, value)
    listing = fill(EventCheckInList, tenant.ctx, event=parent, makerspace=tenant.space)
    row = stamp(fill(EventCheckInListScan, tenant.ctx, checkin_list=listing), scanned_at=value)  # ``scanned_at`` is auto_now_add
    row.parent = parent
    return row


def _undo(invoke, tenant, at, row):
    try:
        invoke(row.parent, actor=tenant.actor, list_id=row.checkin_list_id, scan_id=row.pk)
    except APIException:
        return []
    return [row.pk]


def _survey(tenant, value):
    from apps.events.models import EventFeedbackSurvey
    parent = event(tenant, value, starts_at=value - timedelta(hours=2), ends_at=value)
    row = fill(EventFeedbackSurvey, tenant.ctx, event=parent, is_open=False,
               title="Census feedback",
               questions=[{"id": "q1", "type": "short_text", "label": "How was it?", "options": [], "required": False}])
    row.parent = parent
    return row


def _open(invoke, tenant, at, row):
    from apps.events.exceptions import EventInvalidTransition
    try:
        invoke(row.parent, actor=tenant.actor)
    except EventInvalidTransition:
        return []
    return [row.pk]


_CHECKIN, _FEEDBACK = "events.checkin_lists", "events.services_feedback"
CASES = {
    key(_CHECKIN, "undo"): liveness(key(_CHECKIN, "undo"), ((_scan, "live_gte", timedelta(seconds=60)),), _undo,
                                    scoped=False, per_probe=True),
    key(_FEEDBACK, "open_survey"): liveness(key(_FEEDBACK, "open_survey"), ((_survey, "due_lte", ZERO),), _open,
                                            scoped=False, per_probe=True),
}
DATABASE_CASES = set(CASES)

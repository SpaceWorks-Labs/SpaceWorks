"""Round 25 shard 07 (decisions 627, 760): mentoring analytics and round management on the r17 programme world (``round11_r17_world.help_world``), New York space, real commands.

* ``mentoring.analytics.summary``       an attention mute hides the nudges only while ``muted_until > now`` (STRICT: at the instant the nudge shows again); a lease counts as expired once
                                        ``expires_at <= now`` (INCLUSIVE) and its team has no completed check-in
* ``round_management.save.mutate``      a round window must satisfy ``event.starts_at <= opens_at < closes_at <= event.ends_at``: the edges are accepted, one microsecond outside either edge or an empty window is refused
"""
from datetime import timedelta
from uuid import uuid4

from rest_framework.exceptions import ValidationError

from tests.census.round11_r17_world_census_D04 import DAY, help_world, probes, set_event_window
from tests.census.round11_r21_08_census_D04 import _lease, _round, _windows, _far
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

_M = "events.mentoring."


def summary(scenario, patch):
    from apps.events.mentoring.analytics import summary as run
    from apps.events.mentoring.models_operations import MentorAttentionPreference
    w = help_world(scenario, patch)
    _windows(w, _far(w), _far(w))
    _lease(w, _round(w, 1), 0, expires_at=w.end, started_at=w.end - timedelta(minutes=20))  # expires AT ``end``
    _lease(w, _round(w, 2), 1, expires_at=w.end + DAY, started_at=w.end - timedelta(minutes=20))  # a long visit still running
    manager = w.adapter.issuer
    MentorAttentionPreference.objects.create(event=w.event, makerspace=w.space, member=manager, muted_until=w.end)
    for at, muted, expired in zip(probes(scenario)[1], (True, False, False), (0, 1, 1), strict=True):
        freeze(patch, at)
        out = run(actor=manager, event=w.event)
        assert (out["nudges"] == []) is muted, (scenario.name, at, out["nudges"])
        assert out["expired_leases"] == expired, (scenario.name, at, out["expired_leases"])
        assert out["attention_preference"]["muted_until"] == w.end, (scenario.name, at)


def save(scenario, patch):
    from apps.events.mentoring import round_management
    from apps.events.mentoring.models_rounds import MentorRound
    w = help_world(scenario, patch)
    starts, ends = w.end - 3 * DAY, w.end + 3 * DAY
    set_event_window(w, starts_at=starts, ends_at=ends)
    freeze(patch, w.end)
    for index, (opens, closes, ok) in enumerate(((starts, ends, True), (starts - EDGE, ends, False), (starts, ends + EDGE, False), (ends, ends, False), (starts, starts, False)), 1):
        payload = {"operation_id": uuid4(), "expected_version": 0, "index": index, "key": f"r25-{index}-{uuid4().hex[:6]}", "label": "Census round", "opens_at": opens, "closes_at": closes}
        try:
            row = round_management.save(actor=w.adapter.issuer, event_id=w.event.pk, payload=payload)
            accepted = True
        except ValidationError:
            accepted = False
        assert accepted is ok, (scenario.name, opens, closes)
        if ok:
            saved = MentorRound.objects.get(event=w.event, key=payload["key"])
            assert (saved.opens_at, saved.closes_at) == (starts, ends), scenario.name


CASES = {
    key(_M + "analytics", "summary"): summary,
    key(_M + "round_management", "save.mutate"): save,
}
DATABASE_CASES = set(CASES)

"""Round 23 shard 12 (decisions 627, 760): prize claims on the CX world + ``prize_world_cx11a_a2.prize`` (published award, confirmed share), New York space, real commands.

The claim window is N CALENDAR days after the announcement in the space zone (here 1 day, announced at 12:00 local on the day before the scenario day, so it closes at 12:00 local on the scenario day);
the boundary below is STRICT (``now > deadline``): the deadline instant itself is still inside the window.

* ``prize_reads.my_prizes``     the ``claim`` action is offered up to and AT the deadline and withdrawn one microsecond later
"""
from datetime import datetime, time, timezone as dt_timezone
from zoneinfo import ZoneInfo

from tests.census.round11_r23_world_cx_census_D04 import DAY, EDGE, cx_world, freeze
from tests.census.scenarios_census_D04 import key

_J = "events.judging."


def _window(scenario, w, patch):
    from apps.events.judging.models_options import HackathonProgrammeOptions
    from tests.events.prize_world_cx11a_a2 import prize
    published = datetime.combine(scenario.date - DAY, time(12), tzinfo=ZoneInfo("America/New_York")).astimezone(dt_timezone.utc)
    freeze(patch, published)  # an announcement is append-only: it is created AT the announcement instant
    award, share, _ = prize(w.rows)
    HackathonProgrammeOptions.objects.filter(event=w.event).update(prize_claim_days=1)
    deadline = datetime.combine(scenario.date, time(12), tzinfo=ZoneInfo("America/New_York")).astimezone(dt_timezone.utc)
    return award, share, deadline


def my_prizes(scenario, patch):
    from apps.events.judging.prize_reads import my_prizes as read
    with cx_world(scenario, patch, plain=True) as w:
        award, share, deadline = _window(scenario, w, patch)
        member = w.rows["membership"].user
        for at, offered in zip((deadline - EDGE, deadline, deadline + EDGE), (True, True, False), strict=True):
            freeze(patch, at)
            rows = [row for row in read(member, w.space.pk) if row["award_id"] == award.pk]
            assert len(rows) == 1 and rows[0]["claim_deadline"] == deadline, (scenario.name, at, rows)
            assert ("claim" in rows[0]["allowed_actions"]) is offered, (scenario.name, at, rows[0]["allowed_actions"])


CASES = {
    key(_J + "prize_reads", "my_prizes"): my_prizes,
}
DATABASE_CASES = set(CASES)

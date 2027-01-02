"""Round 23 CX world (decision 760 rules): the retained events world of ``tests/modules/test_switch_matrix_objects_ev_world.world`` (event, hackathon config, team, frozen
submission snapshot, prize, weighted + pairwise rounds, mentoring, shifts, campaign, registration, ...) plus ``tests/events/judging_world_cx11a_a2`` / ``prize_world_cx11a_a2``.

``cx_world(case, patch, plain=False)`` is a context manager (``plain=True`` switches PII encryption off for reads/writes of private columns): the fixed slugs of that world are freed again by rolling back a SAVEPOINT after each scenario, so one adapter can build it five times.
The event window is moved to ``[end - 5 days, end + 30 days)`` (``end`` = the scenario day's New York midnight); ``rows`` is the world dict, ``judge`` / ``actor`` the staff member who also holds
the judge entitlement. Clocks are frozen by the caller with ``freeze``.
"""
from contextlib import contextmanager
from datetime import timedelta
from types import SimpleNamespace as NS

from django.conf import settings as django_settings
from django.db import transaction

from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE

DAY = timedelta(days=1)


def probes(case):
    end = case.bounds[1]
    return end, (end - EDGE, end, end + EDGE)


@contextmanager
def cx_world(case, patch, *, plain=False):
    from apps.events.models import Event
    from apps.makerspaces.models import Makerspace
    from tests.events.judging_world_cx11a_a2 import judge_role
    from tests.modules.test_switch_matrix_objects_ev_world import world
    end = case.bounds[1]
    if plain:  # reads that decrypt private columns need the full admission/key ceremony; the clock logic under proof does not
        patch.setattr(django_settings, "PII_ENCRYPTION_ENABLED", False, raising=False)
    with transaction.atomic():
        # The savepoint stands in for the test-case wrapper: the preparation guards (``in_domain_transaction``) look only at the LAST atomic block.
        transaction.get_connection().atomic_blocks[-1]._from_testcase = True
        space, client, foreign, rows = world(False)
        Makerspace.objects.filter(pk=space.pk).update(timezone="America/New_York")
        space.refresh_from_db()  # the instance the services read must carry the zone
        Event.objects.filter(pk=rows["event"].pk).update(starts_at=end - 5 * DAY, ends_at=end + 30 * DAY, timezone_name="America/New_York")
        rows["event"].refresh_from_db()
        role = judge_role(rows)
        yield NS(rows=rows, event=rows["event"], space=space, actor=rows["role"].member, judge=role, end=end)
        transaction.set_rollback(True)


__all__ = ["DAY", "EDGE", "cx_world", "freeze", "probes"]

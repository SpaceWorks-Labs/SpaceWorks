"""Round 25 shard 03 (decisions 627, 760): the prize rows that need AUTOCOMMIT - the claim / forfeit / share-response commands.

A claim's fields are mandatory-encrypted, so ``prepare_tenant_key`` refuses to run inside ANY atomic block; every census test is one. This shard therefore exports ``TRANSACTIONAL_CASES`` (decision 759 hook in
``registry_census_D04``, round 25): the registry marks those keys ``django_db(transaction=True)`` exactly like the reminder-claim rows. The world is the CX world built WITHOUT the savepoint wrapper (``tx_world``): the fixed
slugs of that world are freed again by flushing the database after each scenario (what pytest-django does after every transactional test). New York space, real commands, real key ceremony (``enabled_encryption``).

* ``prize_claims.submit.run``   a claim is accepted up to and AT the calendar-day deadline (strict ``now > deadline``) and refused ``claim_window_closed`` one tick later
* ``prize_outcomes.forfeit.run`` a prize is forfeited only once ``now > deadline`` (``claim_window_open`` at the deadline itself); the outcome's ``happened_on`` is the space-local date
* ``prize_shares.respond.run``  confirming a proposed share stamps ``confirmed_at = now``
"""
from contextlib import contextmanager
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.round11_r23_12_census_D04 import _window  # noqa: F401  (documented shape: announcement AT the announcement instant)
from tests.census.round11_r23_world_cx_census_D04 import DAY, EDGE, freeze
from tests.census.scenarios_census_D04 import key

_J = "events.judging."
DETAILS = {"holder_name": "Prize Winner", "upi_id": "winner@bank"}


@contextmanager
def tx_world(case, patch):
    from django.core.management import call_command
    from django.test import override_settings
    from apps.events.models import Event
    from apps.makerspaces.models import Makerspace
    from tests.events.judging_world_cx11a_a2 import judge_role
    from tests.modules.test_switch_matrix_objects_ev_world import world
    end = case.bounds[1]
    try:
        with override_settings(PII_ENCRYPTION_ENABLED=False):
            space, client, foreign, rows = world(False)
        Makerspace.objects.filter(pk=space.pk).update(timezone="America/New_York")
        space.refresh_from_db()
        Event.objects.filter(pk=rows["event"].pk).update(starts_at=end - 5 * DAY, ends_at=end + 30 * DAY, timezone_name="America/New_York")
        rows["event"].refresh_from_db()
        judge_role(rows)
        yield NS(rows=rows, event=rows["event"], space=space, actor=rows["role"].member, member=rows["membership"].user, end=end)
    finally:
        call_command("flush", verbosity=0, interactive=False)


def _prize(case, w, patch, **kwargs):
    from datetime import datetime, time, timezone as dt_timezone
    from zoneinfo import ZoneInfo
    from apps.events.judging.models_options import HackathonProgrammeOptions
    from tests.events.prize_world_cx11a_a2 import prize
    published = datetime.combine(case.date - DAY, time(12), tzinfo=ZoneInfo("America/New_York")).astimezone(dt_timezone.utc)
    with patch.context() as early:
        freeze(early, published)  # an announcement is append-only: created AT the announcement instant
        award, share, _ = prize(w.rows, **kwargs)
    HackathonProgrammeOptions.objects.filter(event=w.event).update(prize_claim_days=1)
    return award, share, datetime.combine(case.date, time(12), tzinfo=ZoneInfo("America/New_York")).astimezone(dt_timezone.utc)


@contextmanager
def _keys(space):
    from django.test import override_settings
    from tests.encryption.conftest import enabled_encryption
    with enabled_encryption(), override_settings(EVENT_PAYOUT_TENANT_POLICIES={str(space.pk): {"templates": [["IN", "upi", "in_upi", 1]]}}):
        yield


def _body(**fields):
    return {"operation_id": str(uuid4()), "expected_version": 0, **fields}


def submit(scenario, patch):
    from apps.events.judging import prize_claims
    from apps.events.judging.errors import ProgrammeError
    with tx_world(scenario, patch) as w:
        award, share, deadline = _prize(scenario, w, patch)
        with _keys(w.space):
            for at, closed in ((deadline + EDGE, True), (deadline, False)):
                with patch.context() as clock:
                    freeze(clock, at)
                    try:
                        out, error = prize_claims.submit(w.event.pk, award.pk, actor=w.member, data=_body(country="IN", method="upi", details=DETAILS)), None
                    except ProgrammeError as exc:
                        out, error = None, exc
                if closed:
                    assert error is not None and error.detail["code"] == "claim_window_closed", (scenario.name, at, error, out)
                else:
                    assert error is None and out["state"] == "submitted" and out["share_id"] == share.pk, (scenario.name, at, error, out)


def forfeit(scenario, patch):
    from apps.events.judging import prize_outcomes
    from apps.events.judging.errors import ProgrammeError
    from apps.events.judging.models_prize_money import HackathonPrizeOutcome
    from apps.makerspaces.local_time import to_local
    with tx_world(scenario, patch) as w:
        award, share, deadline = _prize(scenario, w, patch)
        with _keys(w.space):
            for at, open_ in ((deadline - EDGE, True), (deadline, True), (deadline + EDGE, False)):
                with patch.context() as clock:
                    freeze(clock, at)
                    try:
                        out, error = prize_outcomes.forfeit(w.event.pk, award.pk, actor=w.actor, data=_body(note="census")), None
                    except ProgrammeError as exc:
                        out, error = None, exc
                if open_:
                    assert error is not None and error.detail["code"] == "claim_window_open", (scenario.name, at, error, out)
                else:
                    assert error is None and out["kind"] == "forfeited", (scenario.name, at, error, out)
                    row = HackathonPrizeOutcome.objects.get(pk=out["id"])
                    assert row.happened_on == to_local(w.space, at).date(), (scenario.name, row.happened_on)


def respond(scenario, patch):
    from apps.events.judging import prize_shares
    from apps.events.judging.models_prize_money import HackathonPrizeShare
    with tx_world(scenario, patch) as w:
        award, share, deadline = _prize(scenario, w, patch, proposed=True)
        with _keys(w.space), patch.context() as clock:
            freeze(clock, w.end)
            prize_shares.respond(w.event.pk, share.pk, actor=w.member, data={**_body(), "expected_version": share.version}, accept=True)
        row = HackathonPrizeShare.objects.get(pk=share.pk)
        assert (row.state, row.confirmed_at) == ("confirmed", w.end), scenario.name


CASES = {
    key(_J + "prize_claims", "submit.run"): submit,
    key(_J + "prize_outcomes", "forfeit.run"): forfeit,
    key(_J + "prize_shares", "respond.run"): respond,
}
TRANSACTIONAL_CASES = frozenset(CASES)

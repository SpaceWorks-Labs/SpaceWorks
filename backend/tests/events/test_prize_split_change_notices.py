"""D15 round 3: a member whose prize share is taken away or set by staff is told, with their own amount only."""
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from apps.events.judging import prize_shares
from tests.hackmoney_local.helpers import world  # noqa: F401

pytestmark = [pytest.mark.area_events, pytest.mark.area_notifications]

LEADER, KEPT, DROPPED, ADDED = 1, 2, 3, 4


def held(amount, state="confirmed"):
    return (Decimal(amount), state)


def told(before, after, *, actor, recorded):
    with patch("apps.events.judging.options.currency", return_value="inr"), \
            patch("apps.events.judging.prize_notices.prize_step_notice") as notice:
        prize_shares._tell_changes(SimpleNamespace(makerspace=None), before, after,
                                   actor=SimpleNamespace(pk=actor), ref_id=77, recorded=recorded)
    assert {call.args[2:] for call in notice.call_args_list} <= {("prize_split_changed", 77)}
    return {call.args[1]: (call.kwargs["old"], call.kwargs["new"]) for call in notice.call_args_list}


def test_a_new_proposal_tells_only_the_member_left_out():
    before = {LEADER: held("500"), KEPT: held("300", "proposed"), DROPPED: held("200")}
    after = {LEADER: held("600"), KEPT: held("400", "proposed"), ADDED: held("10", "proposed")}
    assert told(before, after, actor=LEADER, recorded=False) == {DROPPED: ("INR 200.00", "")}


def test_a_split_recorded_by_staff_tells_each_changed_member_their_own_amounts():
    before = {LEADER: held("500"), KEPT: held("300", "proposed"), DROPPED: held("200")}
    after = {LEADER: held("500"), KEPT: held("300"), ADDED: held("200")}
    assert told(before, after, actor=99, recorded=True) == {
        KEPT: ("INR 300.00", "INR 300.00"), DROPPED: ("INR 200.00", ""), ADDED: ("", "INR 200.00")}


@pytest.mark.django_db
def test_a_dropped_member_is_told_once_also_on_a_replay(world, settings, django_capture_on_commit_callbacks):  # noqa: F811
    from apps.integrations.models_contract import NotificationEnvelope
    from tests.hackmoney_local.helpers import command
    from tests.hackmoney_local.prize_helpers import user, winning_award

    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    award, members = winning_award(world)
    both = [{"member_id": members[0], "amount": "600.00"}, {"member_id": members[1], "amount": "400.00"}]
    prize_shares.propose(world.event.pk, award.pk, actor=user(members[0]), data=command(0, shares=both))
    alone = command(0, shares=[{"member_id": members[0], "amount": "1000.00"}])
    for _ in range(2):
        with django_capture_on_commit_callbacks(execute=True):
            prize_shares.propose(world.event.pk, award.pk, actor=user(members[0]), data=alone)
    rows = NotificationEnvelope.objects.filter(event="prize_split_changed")
    assert list(rows.values_list("recipient_id", flat=True)) == [members[1]]

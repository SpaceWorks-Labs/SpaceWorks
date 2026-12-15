"""Round 28 shard 17 (decisions 627, 760): prize split replacement on the CX world (``cx_world`` + ``prize_world_cx11a_a2.prize``, New York space), real function.

* ``judging.prize_shares._replace``  a replaced split stamps ``confirmed_at = now`` on the shares whose member already confirmed, and leaves ``confirmed_at`` empty on the proposed ones
"""
from decimal import Decimal

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r23_world_cx_census_D04 import cx_world, freeze, probes
from tests.census.scenarios_census_D04 import key


def replace(invoke, case, patch):
    from apps.events.judging.models_prize_money import HackathonPrizeShare
    from tests.events.prize_world_cx11a_a2 import prize
    with cx_world(case, patch) as w:
        award, share, _ = prize(w.rows)
        member = w.rows["membership"].user.pk
        other = w.actor.pk
        for at in probes(case)[1]:
            freeze(patch, at)
            rows = [{"member_id": member, "amount": Decimal("6")}, {"member_id": other, "amount": Decimal("4")}]
            made, _, _ = invoke(w.event, award, rows, actor=w.actor, confirmed_for={member})
            got = {row.member_id: (row.state, row.confirmed_at) for row in HackathonPrizeShare.objects.filter(award=award, pk__in=[m.pk for m in made])}
            assert got == {member: ("confirmed", at), other: ("proposed", None)}, (case.name, at, got)


CASES = {key("events.judging.prize_shares", "_replace"): callable_case(key("events.judging.prize_shares", "_replace"), replace)}
DATABASE_CASES = set(CASES)

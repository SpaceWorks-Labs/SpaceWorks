"""Round 32 lane B shard 09 (decisions 627, 760, 1016): programme card approval.

World: the A4 matrix world (``tests/modules/test_switch_matrix_objects_ev_world.world``), the space moved to America/New_York.

* ``id_programmes.cards.decide``  approving stamps ``issued_at`` with the call instant and numbers the card with the space's LOCAL approval year: at ``end - 1us`` of the scenario day
  (last local instant) the year is the local year, at ``end`` (next local midnight) the following day's year, which differs only in the ``year_end`` scenario.
"""
from datetime import timedelta

from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)


def decide(case, patch):
    from apps.id_programmes import cards
    from tests.modules.test_switch_matrix_objects_ev_world import world
    space, _client, _foreign, rows = world(False)
    space.timezone = "America/New_York"
    space.save(update_fields=["timezone"])
    programme, actor = rows["programme"], rows["role"].member
    end = case.bounds[1]
    for at, local in ((end - EDGE, case.date), (end, case.date + DAY)):
        card = cards.add(actor, programme, name="Holder " + at.isoformat(), email=f"r32b-{int(at.timestamp())}@example.test")
        freeze(patch, at)
        assert [row.pk for row in cards.decide(actor, programme, "approve", [card.pk])] == [card.pk], (case.name, at)
        card.refresh_from_db()
        assert (card.status, card.issued_at) == ("approved", at), (case.name, at)
        assert f"-{local.year}-" in card.id_number, (case.name, at, card.id_number)


CASES = {key("id_programmes.cards", "decide"): decide}
DATABASE_CASES = set(CASES)

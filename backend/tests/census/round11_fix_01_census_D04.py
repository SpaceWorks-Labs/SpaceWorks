"""Round 11 fix lane ``fix_01`` (decision 627): card numbering year and the card-email day follow the SPACE's clock.

* ``id_programmes.numbering.assign``: the ``{YYYY}`` in a programme card number is the space-local approval year.
  A card approved 23:30 New York on 31 Dec is a ``2024`` card, not the UTC ``2025`` one. Already-numbered cards
  are never touched and the sequence keeps counting.
* ``card_designs.numbering.preview``: the settings sample uses the same local year ``next_number`` will issue.
* ``card_designs.email.sent_today``: the per-day card-email cap counts the space's local day ``[local midnight,
  next local midnight)`` (23 or 25 hours across DST), so a send at 23:30 local is still that day's.
Oracles are literals and ``ZoneInfo`` conversions, independent of ``local_time``.
"""
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round10_expiry_census_D04 import edges
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")


def local_year(instant):
    return instant.astimezone(NY).year


def numbered(case, invoke, patch):
    """``assign``: the year in the number is the local year of ``now``; issued numbers and the sequence are kept."""
    space = case.space()
    for at in (case.now, *edges(case)):
        programme = SimpleNamespace(makerspace=space, id_prefix="CAR", next_sequence=7, save=lambda **kw: None)
        issued = SimpleNamespace(created_at=case.now, pk=1, id_number="CAR-1999-0001", sequence=1)
        fresh = [SimpleNamespace(created_at=case.now, pk=pk, id_number="", sequence=None) for pk in (2, 3)]
        invoke(programme, [fresh[1], issued, fresh[0]], at)
        year = local_year(at)
        assert [card.id_number for card in fresh] == [f"CAR-{year}-0007", f"CAR-{year}-0008"], (case.name, at)
        assert (issued.id_number, issued.sequence) == ("CAR-1999-0001", 1)  # never renumbered
        assert programme.next_sequence == 9
    assert local_year(case.now) == case.date.year  # the scenario instant is still the local day, whatever UTC says


def previewed(case, invoke, patch):
    """``preview``: sample numbers carry the local year (and ``{YY}``) of the current instant."""
    from django.utils import timezone

    space = case.space()
    for at in (case.now, case.bounds[1] - EDGE, case.bounds[1]):
        with patch.context() as clock:
            clock.setattr(timezone, "now", lambda at=at: at)
            rows = invoke(space, "AB", "{PREFIX}-{YYYY}{YY}-{SEQ:2}", count=2)
        year = local_year(at)
        assert rows == [f"AB-{year}{year % 100:02d}-01", f"AB-{year}{year % 100:02d}-02"], (case.name, at)
    assert invoke(space, "AB", "") == []


def sent_today(case, invoke, patch):
    """``sent_today``: card emails created inside the local day count; a minute either side, another kind or
    another space never do."""
    from django.utils import timezone

    from apps.integrations.models import EmailLog
    from tests.census.adapters.d04_world import seed_world

    world, stranger = seed_world(case.now), seed_world(case.now)
    start, end = case.bounds
    instants = {"before": start - EDGE, "open": start, "last": end - EDGE, "after": end}
    for name, at in instants.items():
        for space, kind in ((world.space, "card_designs.card"), (world.space, "other"), (stranger.space, "card_designs.card")):
            row = EmailLog.objects.create(makerspace=space, to_email=f"{name}@example.test", subject=name, source_kind=kind)
            EmailLog.objects.filter(pk=row.pk).update(created_at=at)
    for at in (case.now, start, end - EDGE):
        with patch.context() as clock:
            clock.setattr(timezone, "now", lambda at=at: at)
            assert invoke(world.space) == 2, (case.name, at)  # "open" and "last" only
            assert invoke(stranger.space) == 2, (case.name, at)
    with patch.context() as clock:
        clock.setattr(timezone, "now", lambda: end)  # first instant of the NEXT local day: only "after" is its own
        assert invoke(world.space) == 1, case.name


_WITNESSES = (
    ("id_programmes.numbering", "assign", numbered),
    ("card_designs.numbering", "preview", previewed),
    ("card_designs.email", "sent_today", sent_today),
)
CASES = {key(module, name): callable_case(key(module, name), lambda invoke, scenario, patch, w=witness:
                                          w(scenario, invoke, patch))
         for module, name, witness in _WITNESSES}
DATABASE_CASES = {key("card_designs.email", "sent_today")}

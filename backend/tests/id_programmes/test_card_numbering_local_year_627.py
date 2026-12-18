"""Decision 627: the year in a programme card number is the space's local approval year."""
from datetime import datetime, timezone as utc
from types import SimpleNamespace

from apps.id_programmes.numbering import assign


def _programme(zone):
    return SimpleNamespace(makerspace=SimpleNamespace(timezone=zone), id_prefix="CAR", next_sequence=5,
                           save=lambda **kwargs: None)


def _card(pk, number=""):
    return SimpleNamespace(created_at=datetime(2024, 1, 1, tzinfo=utc.utc), pk=pk, id_number=number, sequence=None)


def test_card_approved_late_on_31_december_new_york_keeps_that_year():
    # 23:30 EST on 31 Dec 2024 is 04:30 UTC on 1 Jan 2025.
    card = _card(1)
    assign(_programme("America/New_York"), [card], datetime(2025, 1, 1, 4, 30, tzinfo=utc.utc))
    assert card.id_number == "CAR-2024-0005"


def test_first_local_instant_of_the_new_year_is_the_new_year():
    card = _card(1)
    assign(_programme("America/New_York"), [card], datetime(2025, 1, 1, 5, 0, tzinfo=utc.utc))
    assert card.id_number == "CAR-2025-0005"


def test_a_zone_ahead_of_utc_is_already_in_the_new_year():
    card = _card(1)  # 23:30 UTC on 31 Dec is 05:00 on 1 Jan in Kolkata
    assign(_programme("Asia/Kolkata"), [card], datetime(2024, 12, 31, 23, 30, tzinfo=utc.utc))
    assert card.id_number == "CAR-2025-0005"


def test_numbers_already_issued_are_never_renumbered_and_the_sequence_continues():
    issued, fresh, programme = _card(1, "CAR-2023-0001"), _card(2), _programme("America/New_York")
    assign(programme, [fresh, issued], datetime(2025, 1, 1, 4, 30, tzinfo=utc.utc))
    assert issued.id_number == "CAR-2023-0001"
    assert (fresh.id_number, programme.next_sequence) == ("CAR-2024-0005", 6)

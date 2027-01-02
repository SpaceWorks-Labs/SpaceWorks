"""The staff-claims switch promises travel claims only; supplies have no claim flow (decision 2149)."""
from apps.makerspaces.capability_definitions_r3_events_b6 import definitions


def test_the_staff_claims_switch_names_travel_support_not_any_expense():
    rows = {row[0]: row[3] for row in definitions(lambda *args, **kwargs: args)}
    text = rows["events.staff_claims"]
    assert "travel-support claim" in text
    for category in ("rail", "air", "bus", "ground transport", "lodging"):
        assert category in text
    assert "expense claim" not in text

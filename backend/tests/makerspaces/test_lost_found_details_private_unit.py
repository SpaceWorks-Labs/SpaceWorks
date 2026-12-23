"""screens-07 F8, database-free: what identifies a found item goes to staff and never to members."""
from datetime import date
from types import SimpleNamespace

from apps.makerspaces.lost_found_views import LostFoundMemberItemSerializer, LostFoundStaffItemSerializer
from apps.makerspaces.models_lost_found import LostFoundItem


def _item(**changes):
    return LostFoundItem(pk=1, description="Phone", details="Cracked corner, blue case", found_on=date(2026, 12, 1), **changes)


def test_the_member_payload_has_no_identifying_details():
    row = LostFoundMemberItemSerializer(_item(), context={"user_id": 7}).data
    assert "details" not in row and "Cracked" not in str(row)


def test_staff_read_the_details_and_learn_of_a_claim_they_may_not_name():
    item = _item(claim_requested_by_id=9)
    item._state.fields_cache["claim_requested_by"] = SimpleNamespace(get_full_name=lambda: "Sam Young", email="s@example.org")
    row = LostFoundStaffItemSerializer(item, context={"visible_claimants": {1, 2}}).data
    assert row["details"] == "Cracked corner, blue case"
    assert (row["claim_pending"], row["claim_requested_by_name"]) == (True, "")

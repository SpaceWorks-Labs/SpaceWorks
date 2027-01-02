"""R9 lane A shard 03 (round 9): one INVARIANTS-decided 404.

* `CardVerificationStaffView.get` (`admin/card-verifications/<token>/staff`): `_panel` answers a uniform 404 unless the actor
  holds `SCAN_MEMBER_CARDS` in the card's space (and the member is in their scope); INVARIANTS "Member cards, ID
  programmes and event cards" states exactly that, so the row is `decided_404` with the citation (reviewed addition to
  `REVIEWED_DECIDED_404` in `test_decided_404_census_D07.py`).
"""
ROWS = (
    ("apps.card_designs.views_verify_staff", "CardVerificationStaffView", "GET",
     (("decided_404", ("scan_member_cards",)),),
     ("Member cards, ID programmes and event cards",
      "answers a uniform 404 outside `SCAN_MEMBER_CARDS` scope")),
)

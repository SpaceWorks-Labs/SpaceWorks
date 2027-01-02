"""space-clock-r2 F5: each ledger row carries its own space's zone, because the ledger can list several spaces and a
due day is the space's. DB-free on the row builder."""

from apps.operations.ledger_units import _public_row


def test_a_ledger_row_carries_its_space_zone():
    row = {"ledger_source": "request", "ledger_item_name": "Drill", "ledger_container": None, "ledger_request_id": 4,
           "quantity": 1, "ledger_target_label": None, "since": None, "due": None, "ledger_makerspace_id": 2,
           "reference_id": 9, "ledger_status": "issued", "ledger_product_id": 3, "holder_sort_id": 5,
           "ledger_item_id": 7, "loan_id": None}
    payload = _public_row(row, {4: "Ada"}, {}, {2: "Pacific/Chatham"})
    assert payload["timezone"] == "Pacific/Chatham"
    assert _public_row(row, {}, {}, {})["timezone"] == ""

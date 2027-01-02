"""backend-B25-r8 F5: staff see which case a double refund belongs to and which still asks for money."""
from apps.audit.presentation_catalog_payments import ENTRIES


def test_the_duplicate_refund_entry_shows_its_cases():
    entry = next(row for row in ENTRIES if row.action == "payment.refund_duplicate")

    assert {"case_id", "open_case_id"} <= set(entry.permitted_meta_paths)

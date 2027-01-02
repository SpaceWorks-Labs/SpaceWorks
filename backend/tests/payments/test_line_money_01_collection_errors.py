import pytest
from django.db import IntegrityError

from apps.payments import collection_sheet
from tests.payments.test_collection_sheet_cx9_wp5r3a import row, setup


@pytest.mark.django_db
def test_collection_sheet_hides_database_error_details(monkeypatch):
    scenario = setup()

    def fail(*args):
        raise IntegrityError("DETAIL: Failing row contains internal data")

    monkeypatch.setattr(collection_sheet, "_record_row", fail)
    response = scenario.client.post(scenario.url, {"rows": [row(scenario.payment)]}, format="json")

    assert response.status_code == 200
    assert response.json()["results"] == [{
        "index": 0, "payment_id": scenario.payment.pk, "outcome": "failed", "code": "invalid",
        "detail": "This row could not be recorded.",
    }]

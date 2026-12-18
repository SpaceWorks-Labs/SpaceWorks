from unittest.mock import Mock

import pytest
from botocore.parsers import ResponseParserError
from rest_framework.exceptions import ValidationError

from apps.card_designs import staff_card_services, stocks, storage


def test_a_malformed_storage_reply_is_a_typed_failure_and_optional_reads_fall_back(monkeypatch):
    client = Mock()
    client.get_object.side_effect = ResponseParserError("Invalid storage response")
    monkeypatch.setattr(storage, "_client", lambda: client)
    with pytest.raises(storage.StorageUnavailable) as caught:
        storage.get_bytes("private-object")
    assert isinstance(caught.value.__cause__, ResponseParserError)
    assert storage.read_optional("private-object") is None


def test_staff_card_bulk_reason_does_not_depend_on_the_error_language():
    refusal = staff_card_services.StaffCardAlreadyIssued({"detail": "Carte déjà délivrée."})
    assert (refusal.status_code, refusal.get_codes()) == (400, {"detail": "invalid"})
    assert staff_card_services._reason(refusal) == "already_issued"


def test_stock_rejects_non_string_choice_as_a_field_error():
    with pytest.raises(ValidationError) as caught:
        stocks.dimensions([])
    assert (caught.value.status_code, caught.value.get_codes()) == (400, {"stock": "invalid"})

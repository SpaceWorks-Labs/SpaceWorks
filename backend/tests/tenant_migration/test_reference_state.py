import json
from types import SimpleNamespace

import pytest
from django.db import transaction

from apps.tenant_migration.reference_state import ReferenceState
from apps.tenant_migration.verification import _verify_loan_reference_list


class OrdinaryProvenanceReferences(ReferenceState):
    def __init__(self):
        pass

    def get(self, model_label, source_object_id, field_name):
        assert (model_label, source_object_id, field_name) == (
            "hardware_requests.PublicToolLoan",
            41,
            "asset_ids",
        )
        return {"kind": "ordinary_provenance", "detail": "bare provenance detail"}


class RemappedAssetIds:
    def lookup(self, model, source_id):
        assert model._meta.label == "inventory.InventoryAsset"
        return {17: 701}[int(source_id)]


def test_loan_list_verification_ignores_ordinary_provenance_record():
    source = {"id": 41, "asset_ids": json.dumps([17])}
    actual = {"asset_ids": [701]}

    _verify_loan_reference_list(
        source,
        actual,
        RemappedAssetIds(),
        OrdinaryProvenanceReferences(),
        "asset_ids",
        "inventory.InventoryAsset",
    )


SIDECARS = ("migration/reference_provenance.jsonl", "migration/external_references.jsonl")


def _two_full_batches_and_more():
    """501 records per sidecar, so the last one of each only lands if the remainder is inserted."""
    rows = {path: [{"source_model_label": f"test.Model{index}", "source_object_id": number, "field_name": "f",
                    "kind": "ordinary_provenance", "detail": {"n": number}} for number in range(501)]
            for index, path in enumerate(SIDECARS)}
    return SimpleNamespace(json_lines=lambda path: iter(rows[path]), rows=lambda _label: [])


def test_every_record_of_both_sidecars_is_inserted_in_bounded_batches():
    inserted = []

    class Recording(ReferenceState):
        def __init__(self):
            pass

        def _insert(self, batch):
            inserted.append([(row[0], row[1]) for row in batch])

    Recording()._load(_two_full_batches_and_more())
    assert [len(batch) for batch in inserted] == [500, 1, 500, 1]
    assert [row for batch in inserted for row in batch] == [
        (f"test.Model{index}", str(number)) for index in (0, 1) for number in range(501)]


@pytest.mark.django_db
def test_records_past_the_first_batch_can_be_read_back():
    with transaction.atomic():
        state = ReferenceState(_two_full_batches_and_more())
        assert state.count() == 1002
        assert state.get("test.Model0", 500, "f")["detail"] == {"n": 500}
        assert state.get("test.Model1", 500, "f")["kind"] == "external_reference"

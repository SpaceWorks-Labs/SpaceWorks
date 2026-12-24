"""Venue debt must never silently disappear at portable-import materialization. No database.

The importer used to refuse the whole archive when a venue payment's fee was gone. Decision 2214:
every payment for a purged subject travels, marked as purged.
"""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.apps import apps

from apps.tenant_migration import purged_payment_subjects as purged
from apps.tenant_migration.insertion_errors import ImportVerificationError
from apps.tenant_migration.references import PAYMENT_SUBJECT_REFERENCES
from apps.tenant_migration.row_dispositions import row_disposition
from apps.tenant_migration.schemas import validate_snapshot
from apps.tenant_migration.semantic_remap import remap_semantic_references

SUBJECTS = ("event_venue_fee", "booking", "event_registration", "machine_service_request")


def marker(pk, **detail):
    return {"source_model_label": "payments.Payment", "source_object_id": str(pk),
            "field_name": "subject_id", "kind": "orphaned_payment_subject", "detail": detail}


def _references(*orphans):
    known = {(str(row["source_object_id"]), row["field_name"]): row for row in orphans}
    return SimpleNamespace(purged_payment_subjects={}, get=lambda _label, pk, field: known.get((str(pk), field)))


def _payment(pk, subject_type="booking", subject_id=70):
    return {"id": str(pk), "subject_type": subject_type, "subject_id": subject_id, "event_id_snapshot": None}


@pytest.mark.parametrize("subject_type", SUBJECTS)
def test_a_payment_for_a_purged_subject_is_kept_and_points_at_nothing_live(subject_type):
    source = _payment(41, subject_type)
    # The sidecar names another type: the payment row's own type decides which table the id comes from.
    other = SUBJECTS[(SUBJECTS.index(subject_type) + 1) % len(SUBJECTS)]
    references = _references(marker(41, subject_type=other, target_model_label=PAYMENT_SUBJECT_REFERENCES[other]))
    pk_map = Mock(reserve_inert=Mock(return_value=9001), lookup=Mock(side_effect=AssertionError("no live subject")))
    row = dict(source)
    assert row_disposition("payments.Payment", source, references) == "insert"
    assert remap_semantic_references("payments.Payment", source, row, pk_map, references)
    assert row["subject_id"] == 9001
    pk_map.reserve_inert.assert_called_once_with(apps.get_model(PAYMENT_SUBJECT_REFERENCES[subject_type]))


def test_every_charge_of_one_purged_subject_keeps_one_id():
    references = _references(marker(1), marker(2), marker(3))
    pk_map = Mock(reserve_inert=Mock(side_effect=[501, 502]))
    ids = [purged.inert_subject_id(_payment(pk, subject_id=subject), pk_map, references)
           for pk, subject in ((1, 70), (2, 70), (3, 71))]
    assert ids == [501, 501, 502]


def test_a_retained_subject_is_still_remapped():
    source = _payment(2, "event_venue_fee")
    row = dict(source)
    remap_semantic_references("payments.Payment", source, row, Mock(lookup=Mock(return_value=880)), _references())
    assert row["subject_id"] == 880


@pytest.mark.parametrize("live,stored,refused", [(False, 501, False), (True, 501, True), (False, 502, True)])
def test_the_import_refuses_when_the_kept_payment_points_at_a_live_record(monkeypatch, live, stored, refused):
    model = Mock()
    model._base_manager.filter.return_value.exists.return_value = live
    monkeypatch.setattr(purged.apps, "get_model", lambda _label: model)
    pk_map, references = Mock(reserve_inert=Mock(return_value=501)), _references(marker(1))
    if refused:
        with pytest.raises(ImportVerificationError):
            purged.verify_inert(_payment(1), {"subject_id": stored}, pk_map, references)
    else:
        purged.verify_inert(_payment(1), {"subject_id": stored}, pk_map, references)


def test_the_marker_names_the_purged_record():
    other = {**marker(9), "source_model_label": "audit.AuditLog"}
    record = marker(41, source_target_id="70", subject_type="booking", subject_label="Laser room",
                    target_model_label="bookings.Booking")
    [found] = purged.marker_records(SimpleNamespace(json_lines=lambda _path: iter([other, record])))
    assert found["target_model_label"] == "payments.Payment" and found["target_object_id"] == "41"
    assert found["snapshot"] == {"source_id": 70, "target_model_label": "bookings.Booking",
                                 "state": "purged", "label": "Laser room"}
    validate_snapshot(found["source_model_label"], found["field_name"], found["snapshot"])

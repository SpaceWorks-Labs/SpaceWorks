"""Decision 2450: every record with protected text that refuses a later save has its own way to be encrypted."""
import importlib
import inspect

from django.apps import apps

from apps.encryption.append_only import APPEND_ONLY_LABELS
from apps.encryption.maintenance_programme import IMMUTABLE_LABELS, MANDATORY_SOURCE_LABEL
from apps.encryption.registry import fields_for_label, registered_labels

# Their own model or trigger lets them be encrypted only under the closed fence, with ``--fence-operation``.
FENCED_LABELS = frozenset({
    "events.StageFormResponseRevision", "integrations.MessagingConsent",
    "devices.PrinterJob", "makerspaces.GuardianConsent",
    "event_reimbursements.ClaimAppeal", "event_reimbursements.ClaimAttendanceAttestation", "event_reimbursements.ClaimDecision",
    "event_reimbursements.ClaimLine", "event_reimbursements.ClaimLineDecision",
    "event_reimbursements.ClaimScreeningReview", "payments.EventPayeeReview", "payments.PayoutHold",
    "payments.ReceiptAllocationOverride",
})

# These freeze a price or a receipt only. Saving them again with that unchanged is allowed, and it encrypts them.
PARTLY_FROZEN = frozenset({"bookings.Booking", "payments.Donation", "shop.ShopOrder"})


def _refuses_a_later_save(model):
    for owner in model.__mro__:
        save = owner.__dict__.get("save")
        if save is None or not owner.__module__.startswith("apps.") or owner.__name__ == "ScopedPiiModelMixin":
            continue
        source = inspect.getsource(save)
        if "raise " in source and any(word in source for word in ("_state.adding", "self.pk", "maintenance")):
            return True
    return False


def test_every_record_that_refuses_a_save_has_a_way_to_be_encrypted():
    optional = {label for label in registered_labels() if not any(f.encryption_required for f in fields_for_label(label))}
    refusing = {label for label in optional if _refuses_a_later_save(apps.get_model(label))}
    assert refusing >= APPEND_ONLY_LABELS - {
        "events.EventAttendanceCertificate", "events.EventBroadcast"}  # these two are stopped by their trigger
    unknown = refusing - APPEND_ONLY_LABELS - IMMUTABLE_LABELS - FENCED_LABELS - PARTLY_FROZEN - {MANDATORY_SOURCE_LABEL}
    assert not unknown, "backfill_scoped_pii cannot encrypt these records: give each one a way."


def test_every_protected_column_has_room_for_an_encrypted_value():
    for label in registered_labels():
        for field in fields_for_label(label):
            column = apps.get_model(label)._meta.get_field(field.field_name)
            assert column.get_internal_type() == "TextField", (label, field.field_name)


def test_the_way_back_restores_the_functions_as_they_were():
    first = importlib.import_module("apps.events.migrations.0017_event_feedback_certificates")
    change = importlib.import_module("apps.events.migrations.0116_append_only_backfill")
    for original in (first.RESPONSE_TRIGGER, first.CERTIFICATE_TRIGGER):
        assert original.split("CREATE TRIGGER")[0].strip() in change.BEFORE
    for name in ("events_reject_feedback_response_mutation", "events_guard_certificate_mutation",
                 "events_programme_broadcast_guard"):
        assert change.FORWARD.count(name) == 1
    assert change.FORWARD.count("pii_backfill_row_allowed") == 3
    assert "['answers_snapshot']" in change.FORWARD.split("events_guard_certificate_mutation")[0]
    later = change.FORWARD.split("events_guard_certificate_mutation")[1].split("events_programme_broadcast_guard")
    assert "['recipient_name']" in later[0] and "['subject', 'body']" in later[1]


def test_a_value_is_opened_again_before_it_may_be_written():
    import secrets

    import pytest

    from apps.encryption.append_only import NotReadableAgain, _check_opens_again
    from apps.encryption.crypto import encrypt
    row = apps.get_model("bookings.BookingDepartureEvent")(pk=7, makerspace_id=3)
    field, keys = fields_for_label(row._meta.label)[0], {1: secrets.token_bytes(32)}
    sealed = encrypt("The vice is loose".encode(), keys[1], key_version=1, makerspace_id=3,
                     table=row._meta.db_table, pk=7, field=field.field_name)
    _check_opens_again(row, field, "The vice is loose", sealed, keys)
    with pytest.raises(NotReadableAgain, match="id 7: the encrypted remark does not open"):
        _check_opens_again(row, field, "The vice is fixed", sealed, keys)

"""backend-B22 r4: text a person types that looks like an encrypted value stays harmless text."""
import json
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.core.exceptions import ValidationError

from apps.backup import space_restore_keys
from apps.encryption import key_references, key_reopen, look_alikes, mappers, preparation, readiness, rekey_rows
from apps.encryption.crypto import PiiKeyUnavailable, PiiUnavailable, encrypt
from apps.encryption.look_alikes import COMPOSED_LABELS, KeyHistory, ReservedText, can_be_typed
from apps.encryption.mappers import ScopedPiiModelMixin, ScopedPiiQuerySet
from apps.encryption.registry import all_fields, field_for, fields_for
from apps.hardware_requests.exceptions import workflow_exception_handler

DEK, OTHER = b"d" * 32, b"o" * 32
MAPPED = [item for item in all_fields() if can_be_typed(item)]
MANDATORY = [item for item in all_fields() if item.encryption_required]
EVERY = pytest.mark.parametrize("field", MAPPED + MANDATORY, ids=lambda item: f"{item.model_label}.{item.field_name}")
OFF_AND_ON = pytest.mark.parametrize("enabled", [False, True], ids=["off", "on"])
BROKEN = "pii:gcm:v1:1:hello"
REQUEST = "hardware_requests.HardwareRequest"


def _sealed(version, dek=DEK, *, table="t", pk=7, field="f", text=b"Real Person"):
    return encrypt(text, dek, key_version=version, makerspace_id=5, table=table, pk=pk, field=field)


@pytest.fixture
def switch(settings, monkeypatch):
    """Space 5 with one data key, version 1; no database behind it."""
    history = SimpleNamespace(value=KeyHistory(True, frozenset({1})))

    def get_dek(_space, version, *, mandatory=False):
        if version != 1:
            raise PiiKeyUnavailable()
        return DEK

    def turn(enabled, known=None):
        settings.PII_ENCRYPTION_ENABLED, settings.PII_ENCRYPTION_DUAL_READ = enabled, True
        history.value = known or KeyHistory(enabled, frozenset({1}))

    for module in (mappers, look_alikes):
        monkeypatch.setattr(module, "makerspace_id_for", lambda _row, _field: 5)
    monkeypatch.setattr(mappers, "get_dek", get_dek)
    monkeypatch.setattr(preparation, "require_prepared_for_programme", lambda _tenant: None)
    monkeypatch.setattr(look_alikes, "key_history", lambda _space: history.value)
    return turn


def _loaded(field, raw):
    row = apps.get_model(field.model_label)()
    row._state.adding, row.pk = False, 7
    row.__dict__[field.field_name] = raw
    return row


def _read(row, field):
    return ScopedPiiModelMixin.__getattribute__(row, field.field_name)


@EVERY
@OFF_AND_ON
def test_every_write_refuses_it_in_plain_words(switch, field, enabled):
    switch(enabled)
    model = apps.get_model(field.model_label)
    changed = _loaded(field, "before")
    setattr(changed, field.field_name, BROKEN)
    for text in (BROKEN, _sealed(1), _sealed(9)):
        rows = [model(**{field.field_name: text}), changed]
        if field.model_label in COMPOSED_LABELS:
            for row in rows:
                look_alikes.settle_typed(row)
                assert row.__dict__[field.field_name].startswith(" pii:gcm:v1:")
            assert not look_alikes.settle_update(model, {field.field_name: text})[field.field_name].startswith("pii:")
            continue
        for row in rows:
            for write in (ScopedPiiModelMixin.save, ScopedPiiModelMixin.full_clean):
                with pytest.raises(ReservedText) as refused:
                    write(row)
                assert list(refused.value.message_dict) == [field.field_name] and text not in str(refused.value)
        if not enabled and all(can_be_typed(item) for item in fields_for(model)):
            for write in (lambda: ScopedPiiQuerySet(model).update(**{field.field_name: text}),
                          lambda: ScopedPiiQuerySet(model).bulk_create([rows[0]]),
                          lambda: ScopedPiiQuerySet(model).bulk_update([changed], [field.field_name])):
                with pytest.raises(ReservedText):
                    write()


@EVERY
@OFF_AND_ON
def test_text_already_stored_reads_as_text_and_a_real_value_still_fails_closed(switch, field, enabled):
    switch(enabled)
    table = apps.get_model(field.model_label)._meta.db_table
    real = _sealed(1, table=table, field=field.field_name)
    assert _read(_loaded(field, real), field) == "Real Person"
    for text in (BROKEN, "pii:gcm:v1:", "pii:gcm:v1:x:y", "pii:gcm:v1:" + "9" * 5000 + ":a:b", _sealed(9)):
        if field.encryption_required:
            with pytest.raises(PiiUnavailable):
                _read(_loaded(field, text), field)
        else:
            assert _read(_loaded(field, text), field) == text
    # Encryption was on here at some time and the version exists: a wrong key is never shown as text.
    switch(enabled, KeyHistory(True, frozenset({1, 2})))
    for foreign in (_sealed(1, OTHER, table=table, field=field.field_name), _sealed(2, table=table, field=field.field_name)):
        with pytest.raises(PiiUnavailable):
            _read(_loaded(field, foreign), field)


def test_an_unchanged_value_can_be_assigned_again_and_a_real_one_is_not_typed(switch):
    switch(True)
    field = next(item for item in MAPPED if item.model_label == REQUEST and item.field_name == "requester_name")
    for stored in (BROKEN, _sealed(1, table="hardware_requests_hardwarerequest", field="requester_name")):
        row = _loaded(field, stored)
        row.requester_name = stored
        look_alikes.settle_typed(row)
        row.requester_name = row.requester_name
        look_alikes.settle_typed(row)
    row.requester_name = BROKEN
    assert row.requester_name == BROKEN  # a model that tidies its text before saving can still read it
    row.requester_name = "Asha"
    look_alikes.settle_typed(row)


def test_strict_reading_treats_it_like_any_other_plain_text(switch, settings):
    switch(True)
    settings.PII_ENCRYPTION_DUAL_READ = False
    with pytest.raises(PiiUnavailable):
        _read(_loaded(MAPPED[-1], BROKEN), MAPPED[-1])


def test_the_api_answers_400_with_a_code_and_never_repeats_the_text():
    response = workflow_exception_handler(ReservedText("requester_name"), {})
    assert response.status_code == 400 and response.data["code"] == "reserved_text"
    assert response.data["detail"].startswith("Text cannot start with")
    assert isinstance(ReservedText("x"), ValidationError)  # forms that catch the ordinary refusal show it


def _archive(rows, **manifest):
    return SimpleNamespace(manifest=manifest, replaced_labels=lambda: (REQUEST,), rows=lambda label: rows.get(label, []))


def _required(monkeypatch, value, *, field="requester_name", **manifest):
    table = "hardware_requests_hardwarerequest"
    row = SimpleNamespace(version=1, status="active", makerspace_id=5, broker_backend="local", wrapped_dek=DEK)
    monkeypatch.setattr(key_reopen, "MakerspaceEncryptionKey", SimpleNamespace(
        objects=SimpleNamespace(filter=lambda **_kwargs: [row])))
    monkeypatch.setattr(key_reopen, "broker_for_backend", lambda _backend: SimpleNamespace(
        unwrap_dek=lambda wrapped, _space, _version: wrapped))
    monkeypatch.setattr(space_restore_keys, "returning_rows", lambda model, archive: archive.rows(model._meta.label))
    rows = {REQUEST: [{"pk": 7, "fields": {field: value}},
                      {"pk": 8, "fields": {field: _sealed(1, table=table, pk=8, field=field)}}]}
    return space_restore_keys.required_versions(SimpleNamespace(pk=5), _archive(rows, **manifest))


def test_a_restore_is_not_blocked_by_text_and_still_is_by_a_real_value(monkeypatch, settings):
    settings.PII_ENCRYPTION_ENABLED = True
    recorded = {"encryption_keys": {"encrypted": True, "versions": [1, 2]}}
    never_on = {"encryption_keys": {"encrypted": False, "versions": [1]}}
    assert _required(monkeypatch, BROKEN) == {1}  # incomplete: text, whatever the backup recorded
    assert _required(monkeypatch, _sealed(9), **recorded) == {1}  # the space never had version 9
    assert _required(monkeypatch, _sealed(1, OTHER), **never_on) == set()  # nothing there can be sealed
    for value, manifest in ((_sealed(9), {}), (_sealed(2), recorded), (_sealed(1, OTHER), recorded)):
        with pytest.raises(space_restore_keys.SpaceRestoreError) as refused:
            _required(monkeypatch, value, **manifest)
        assert refused.value.code == "archive_key_mismatch"


def test_a_sealed_only_column_in_a_backup_is_never_taken_for_text():
    for field in MANDATORY:
        rows = [{"pk": 1, "fields": {field.field_name: _sealed(9)}}]
        found = key_references.envelopes_in(field.model_label, rows, KeyHistory(False, frozenset()))
        assert [item[0] for item in found] == [9]
    entry = {"source_dob_envelope": _sealed(3), "reason_envelope": _sealed(4)}
    rows = [{"pk": 1, "fields": {"source_dob_envelope": _sealed(2), "source_history": [entry]}}]
    found = key_references.envelopes_in("events.EventAnswerDerivation", rows, KeyHistory(False, frozenset()))
    assert [item[0] for item in found] == [2, 3, 4]


def test_a_new_key_skips_a_number_that_stored_text_names(monkeypatch):
    class Rows:
        def filter(self, **_kwargs):
            return self
        order_by = values_list = lambda self, *_args, **_kwargs: self

        def distinct(self):
            return ["1", "2", "hello", "4", "9" * 5000]

    monkeypatch.setattr(key_references.apps, "get_model", lambda _label, *_rest: SimpleNamespace(_base_manager=Rows()))
    assert [key_references.next_version(5, latest) for latest in (0, 3, 6)] == [3, 5, 7]


def test_start_up_ignores_a_number_only_text_can_name(monkeypatch):
    monkeypatch.setattr(readiness, "key_history", lambda _space: KeyHistory(True, frozenset({1})))
    optional, histories = MAPPED[0], {}
    assert readiness._typed(histories, optional, 5, "9") and readiness._typed(histories, optional, 5, "hello")
    assert not readiness._typed(histories, optional, 5, "1")
    assert not any(readiness._typed(histories, field, 5, "9") for field in MANDATORY)


def test_a_key_change_moves_the_real_values_of_a_row_that_also_holds_text(monkeypatch):
    table = "hardware_requests_hardwarerequest"
    row = apps.get_model(REQUEST)(requester_name=_sealed(1, table=table, field="requester_name"),
                                  requester_contact_email=BROKEN, requester_contact_phone=_sealed(9))
    row.pk = 7
    moved = rekey_rows._rewrapped(row, REQUEST, 5, 2, {1: DEK, 2: OTHER}, KeyHistory(True, frozenset({1, 2})))
    assert list(moved) == ["requester_name"] and moved["requester_name"].startswith("pii:gcm:v1:2:")


def test_a_document_column_never_starts_like_an_encrypted_value():
    """Forms with their own columns store JSON, so even a bare text answer starts with a quote."""
    model = apps.get_model("events.EventRegistration")
    assert field_for(model, "custom_answers") and "custom_answers" in model.pii_document_fields
    assert not look_alikes.is_envelope(json.dumps(BROKEN))

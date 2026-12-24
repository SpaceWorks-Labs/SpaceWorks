"""backend-B22 r5 F1: a damaged encrypted value stays an error; it is never sealed again as text."""
from types import SimpleNamespace

import pytest
from django.apps import apps

from apps.backup import space_restore_keys
from apps.encryption import look_alike_rows, look_alikes, maintenance, maintenance_programme, preparation, rekey_rows
from apps.encryption.crypto import PiiUnavailable, encrypt
from apps.encryption.look_alikes import KeyHistory
from apps.encryption.maintenance_programme import IMMUTABLE_LABELS
from apps.encryption.registry import fields_for
from tests.encryption.test_look_alike_text_b22r4 import DEK, MAPPED, REQUEST, _loaded, _read, _required, switch  # noqa: F401

TABLE = "hardware_requests_hardwarerequest"
HAD_1 = KeyHistory(True, frozenset({1}))
FIELD = next(item for item in MAPPED if item.model_label == REQUEST and item.field_name == "requester_name")


def _damaged():
    """Values under key 1 of six lengths, cut by 1 to 12 characters or with another last character."""
    for size in range(6, 12):
        real = encrypt(b"A" * size, DEK, key_version=1, makerspace_id=5, table=TABLE, pk=7, field="requester_name")
        yield from (real[:-cut] for cut in range(1, 13))
        yield from (real[:-1] + last for last in "Ab_" if last != real[-1])


def test_it_is_refused_when_read_and_when_saved(switch):  # noqa: F811
    switch(True, HAD_1)
    for raw in _damaged():
        with pytest.raises(PiiUnavailable):
            _read(_loaded(FIELD, raw), FIELD)
        with pytest.raises(PiiUnavailable):  # what the save calls before it encrypts the value again
            look_alikes.open_value(_loaded(FIELD, raw), FIELD, raw, lambda _version: DEK)
    assert _read(_loaded(FIELD, "pii:gcm:v1:1:hello"), FIELD) == "pii:gcm:v1:1:hello"


def test_a_restore_refuses_it(monkeypatch):
    recorded = {"encryption_keys": {"encrypted": True, "versions": [1]}}
    for raw in _damaged():
        with pytest.raises(space_restore_keys.SpaceRestoreError) as refused:
            _required(monkeypatch, raw, **recorded)
        assert refused.value.code == "archive_key_mismatch"


def test_a_key_change_leaves_it_alone_and_counts_it():
    for raw in _damaged():
        with pytest.raises(PiiUnavailable):
            rekey_rows._rewrapped(_loaded(FIELD, raw), REQUEST, 5, 2, {1: DEK, 2: b"n" * 32}, HAD_1)


def test_turning_encryption_on_does_not_seal_it_in_a_permanent_record(monkeypatch):
    field = next(item for item in MAPPED if item.model_label in IMMUTABLE_LABELS)
    row, written = _loaded(field, ""), []
    monkeypatch.setattr(maintenance_programme, "assert_immutable_maintenance", lambda *_args: None)
    monkeypatch.setattr(maintenance_programme, "makerspace_id_for", lambda *_args: 5)
    monkeypatch.setattr(preparation, "prepared_keys", lambda _space: (SimpleNamespace(version=1), {1: DEK}))
    monkeypatch.setattr(look_alikes, "key_history", lambda _space: HAD_1)
    monkeypatch.setattr(maintenance, "write_legacy_values", lambda _row, values, **_kwargs: written.append(values))
    for item in fields_for(row):
        row.__dict__[item.field_name] = ""
    for raw in _damaged():
        row.__dict__[field.field_name] = raw
        maintenance_programme.encrypt_immutable(row)
    assert written and not any(written)


def test_text_is_still_text_without_that_key_or_without_encryption():
    for raw in _damaged():
        assert KeyHistory(True, frozenset({2})).never_sealed(FIELD, raw)
        assert KeyHistory(False, frozenset({1})).never_sealed(FIELD, raw)
        assert not KeyHistory().never_sealed(FIELD, raw)  # the keys are not known


def test_before_encryption_is_first_on_such_text_gets_its_space(monkeypatch):
    texts = {1: "pii:gcm:v1:1:hello", 2: next(_damaged()), 3: "pii:gcm:v1:9:hello"}
    changed = {}

    class Rows:
        model = apps.get_model(REQUEST)

        def filter(self, pk=None, **_kwargs):
            self.pk = pk
            return self

        def order_by(self, *_args):
            return self

        def values_list(self, *_args):
            return [(pk, 5, text) for pk, text in texts.items()]

        def update(self, **values):
            changed[self.pk] = values["requester_name"]

    from contextlib import nullcontext
    key = SimpleNamespace(makerspace_id=5, version=1)
    monkeypatch.setattr(look_alike_rows, "all_fields", lambda: [FIELD])
    monkeypatch.setattr(look_alike_rows, "MakerspaceEncryptionKey", SimpleNamespace(
        objects=SimpleNamespace(all=lambda: [key])))
    monkeypatch.setattr(look_alike_rows, "_dek", lambda _key: DEK)
    monkeypatch.setattr(look_alike_rows, "transaction", SimpleNamespace(atomic=nullcontext))
    monkeypatch.setattr(look_alike_rows, "apps", SimpleNamespace(
        get_model=lambda _label: SimpleNamespace(_base_manager=Rows())))
    assert look_alike_rows.settle_before_encryption() == (2, [])
    assert changed == {1: f" {texts[1]}", 2: f" {texts[2]}"}

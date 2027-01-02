"""backend-B22 r4 L2: moving a space tells typed text from an encrypted value by the rule reading uses."""
from types import SimpleNamespace

import pytest
from django.apps import apps

from apps.encryption.crypto import encrypt
from apps.encryption.look_alikes import KeyHistory, can_be_typed
from apps.encryption.registry import all_fields, fields_for
from apps.tenant_migration import preflight
from apps.tenant_migration.tenant_dump_errors import TenantDumpVerificationError
from apps.tenant_migration.tenant_dump_pii import ENCRYPTED, PLAINTEXT, scan_mapped_pii

BROKEN = "pii:gcm:v1:1:hello"


def _sealed(version):
    return encrypt(b"Asha", b"d" * 32, key_version=version, makerspace_id=5, table="t", pk=1, field="f")


def _scan(field, value, mode, history):
    model = apps.get_model(field.model_label)
    row = {model._meta.get_field(item.field_name).attname: "" for item in fields_for(model)}
    row[model._meta.get_field(field.field_name).attname] = value
    return scan_mapped_pii({field.model_label: (row,)}, mode, history)


@pytest.mark.parametrize("field", [item for item in all_fields() if can_be_typed(item)],
                         ids=lambda item: f"{item.model_label}.{item.field_name}")
def test_old_text_does_not_refuse_a_move_and_a_real_value_still_does(field):
    never_on, was_on = KeyHistory(False, frozenset({1})), KeyHistory(True, frozenset({1}))
    for text, history in ((BROKEN, was_on), (_sealed(9), was_on), (_sealed(1), never_on)):
        assert _scan(field, text, PLAINTEXT, history).plaintext_values == 1
        with pytest.raises(TenantDumpVerificationError, match="non-envelope"):
            _scan(field, text, ENCRYPTED, KeyHistory(True, history.versions - {1}))
    with pytest.raises(TenantDumpVerificationError, match="ciphertext envelope"):
        _scan(field, _sealed(1), PLAINTEXT, was_on)
    with pytest.raises(TenantDumpVerificationError, match="ciphertext envelope"):
        _scan(field, _sealed(9), PLAINTEXT, KeyHistory())  # the keys are not known: in doubt it is a real one
    assert _scan(field, _sealed(1), ENCRYPTED, was_on).envelope_values == 1


def test_a_column_that_is_always_sealed_is_never_text():
    for field in all_fields():
        if not can_be_typed(field):
            with pytest.raises(TenantDumpVerificationError):
                _scan(field, BROKEN, PLAINTEXT, KeyHistory(False, frozenset()))


@pytest.mark.parametrize("value", ["Asha", BROKEN, _sealed(9)])
def test_the_check_before_a_move_names_the_step_that_encrypts_old_text(monkeypatch, value):
    field = next(item for item in all_fields() if item.model_label == "hardware_requests.HardwareRequest")
    row = SimpleNamespace(**{field.field_name: value})
    rows = SimpleNamespace(filter=lambda **_: rows, only=lambda *_: rows, iterator=lambda chunk_size: [row])
    monkeypatch.setattr(preflight, "all_fields", lambda: (field,))
    monkeypatch.setattr(preflight, "every_row", lambda _model: rows)
    monkeypatch.setattr(preflight, "key_history", lambda _space: KeyHistory(True, frozenset({1})))
    space = SimpleNamespace(pk=5)
    with pytest.raises(preflight.SourcePreflightError, match="backfill_scoped_pii --makerspace 5") as refused:
        preflight._check_live_envelopes(space, [])
    assert refused.value.check == "live_envelope_versions" and value not in str(refused.value)
    row.__dict__[field.field_name] = _sealed(1)
    preflight._check_live_envelopes(space, [])

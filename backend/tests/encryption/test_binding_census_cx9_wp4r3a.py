"""Every registered tenant/account field binds its actual table, owner, row and field."""
from uuid import UUID

import pytest
from django.apps import apps

from apps.encryption import account_crypto, account_registry, crypto, registry

pytestmark = pytest.mark.area_tenancy


@pytest.mark.parametrize("scope", ["tenant", "account"])
def test_every_registered_field_roundtrips_unicode_and_refuses_all_binding_substitutions(scope):
    catalogue = registry if scope == "tenant" else account_registry
    cipher = crypto if scope == "tenant" else account_crypto
    owner_key = "makerspace_id" if scope == "tenant" else "user_id"
    entries = catalogue.all_fields()
    expected = {(entry.model_label, entry.field_name) for entry in entries}
    assert expected and len(expected) == len(entries)
    assert set(catalogue.registered_labels()) == {label for label, _ in expected}
    visited = set()
    secret = "Maker café / മലയാളം / 🛠 / e\u0301".encode()
    for entry in entries:
        model = apps.get_model(entry.model_label)
        field = model._meta.get_field(entry.field_name)
        assert field.concrete and not field.is_relation
        binding = {owner_key: 71, "table": model._meta.db_table,
                   "pk": UUID(int=81) if model._meta.pk.get_internal_type() == "UUIDField" else 81,
                   "field": entry.field_name}
        first = cipher.encrypt(secret, b"k" * 32, key_version=1, **binding)
        second = cipher.encrypt(secret, b"k" * 32, key_version=1, **binding)
        assert first != second
        assert cipher.is_envelope(first)
        assert cipher.decrypt(first, b"k" * 32, **binding) == secret
        substitutions = {owner_key: 72, "table": "foreign_table", "pk": 82,
                         "field": "foreign_field"}
        assert set(substitutions) == set(binding)
        for component, replacement in substitutions.items():
            with pytest.raises(crypto.PiiAuthenticationFailed) as failure:
                cipher.decrypt(first, b"k" * 32, **(binding | {component: replacement}))
            assert str(failure.value) == "Protected data is unavailable."
        with pytest.raises(crypto.PiiAuthenticationFailed):
            cipher.decrypt(first, b"x" * 32, **binding)
        visited.add((entry.model_label, entry.field_name))
    assert visited == expected


def test_every_account_field_encrypts_empty_values_and_refuses_tenant_envelopes():
    visited = set()
    for entry in account_registry.all_fields():
        model = apps.get_model(entry.model_label)
        binding = {"user_id": 71, "table": model._meta.db_table,
                   "pk": UUID(int=81), "field": entry.field_name}
        empty = account_crypto.encrypt(b"", b"k" * 32, key_version=1, **binding)
        assert account_crypto.is_envelope(empty)
        assert account_crypto.decrypt(empty, b"k" * 32, **binding) == b""
        tenant = crypto.encrypt(b"private", b"k" * 32, key_version=1,
                                makerspace_id=71, **{key: value for key, value in binding.items() if key != "user_id"})
        with pytest.raises(crypto.PiiMalformedEnvelope):
            account_crypto.decrypt(tenant, b"k" * 32, **binding)
        visited.add((entry.model_label, entry.field_name))
    assert visited == {(entry.model_label, entry.field_name) for entry in account_registry.all_fields()}

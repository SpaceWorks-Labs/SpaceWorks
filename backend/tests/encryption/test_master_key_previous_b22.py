"""backend-B22 F2 (decision 2212): the server reads with the previous master key until a rotation is done."""

import logging
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from django.core.exceptions import ImproperlyConfigured
from django.test import override_settings

from apps.encryption.brokers.local import LocalMasterKeyBroker
from apps.encryption.services import CURRENT, PREVIOUS, UNREADABLE, wrapping_state


def _key():
    return Fernet.generate_key().decode()


@pytest.fixture
def wrapped_under_old():
    old = _key()
    with override_settings(PII_MASTER_KEY=old, PII_MASTER_KEY_PREVIOUS=""):
        return old, LocalMasterKeyBroker().create_dek(7, 3)


def test_reads_fall_back_to_the_previous_key_only_while_it_is_configured(wrapped_under_old):
    old, created = wrapped_under_old
    new = _key()
    with override_settings(PII_MASTER_KEY=new, PII_MASTER_KEY_PREVIOUS=old):
        assert LocalMasterKeyBroker().unwrap_dek(created.wrapped_dek, 7, 3) == created.dek
        with pytest.raises(ImproperlyConfigured):
            LocalMasterKeyBroker().unwrap_with_current(created.wrapped_dek, 7, 3)
    with override_settings(PII_MASTER_KEY=new, PII_MASTER_KEY_PREVIOUS=""):
        with pytest.raises(ImproperlyConfigured):
            LocalMasterKeyBroker().unwrap_dek(created.wrapped_dek, 7, 3)


def test_new_keys_are_always_wrapped_with_the_current_key(wrapped_under_old):
    old, _created = wrapped_under_old
    with override_settings(PII_MASTER_KEY=_key(), PII_MASTER_KEY_PREVIOUS=old):
        made = LocalMasterKeyBroker().create_dek(7, 4)
        assert LocalMasterKeyBroker().unwrap_with_current(made.wrapped_dek, 7, 4) == made.dek


def test_wrong_keys_and_wrong_metadata_still_fail_closed_without_material(wrapped_under_old, caplog):
    old, created = wrapped_under_old
    caplog.set_level(logging.DEBUG)
    with override_settings(PII_MASTER_KEY=_key(), PII_MASTER_KEY_PREVIOUS=_key()):
        with pytest.raises(ImproperlyConfigured) as wrong:
            LocalMasterKeyBroker().unwrap_dek(created.wrapped_dek, 7, 3)
    with override_settings(PII_MASTER_KEY=_key(), PII_MASTER_KEY_PREVIOUS=old):
        for space, version in ((8, 3), (7, 2)):  # another space's or version's key never opens
            with pytest.raises(ImproperlyConfigured):
                LocalMasterKeyBroker().unwrap_dek(created.wrapped_dek, space, version)
    text = str(wrong.value) + caplog.text
    assert old not in text and created.dek.hex() not in text


def test_wrapping_state_names_the_key_that_opens_a_row(wrapped_under_old):
    old, created = wrapped_under_old
    row = SimpleNamespace(wrapped_dek=created.wrapped_dek, makerspace_id=7, version=3)
    with override_settings(PII_MASTER_KEY=old, PII_MASTER_KEY_PREVIOUS=""):
        assert wrapping_state(row) == CURRENT
    with override_settings(PII_MASTER_KEY=_key(), PII_MASTER_KEY_PREVIOUS=old):
        assert wrapping_state(row) == PREVIOUS
    with override_settings(PII_MASTER_KEY=_key(), PII_MASTER_KEY_PREVIOUS=""):
        assert wrapping_state(row) == UNREADABLE

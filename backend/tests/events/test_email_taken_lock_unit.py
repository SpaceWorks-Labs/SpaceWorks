"""Asking whether an address is taken locks no registration: the account's lock comes first (CI 51910081914)."""
from types import SimpleNamespace

import pytest

from apps.events import services_registration_helpers, transfer_recipient


@pytest.mark.parametrize("status, taken", [("registered", True), ("cancelled", False)])
def test_email_taken_reads_the_other_entry_without_locking_it(monkeypatch, settings, status, taken):
    settings.PII_ENCRYPTION_ENABLED = False
    asked = {}

    def existing(event, member, email, generation, event_hash, *, lock=True):
        asked.update(email=email, lock=lock)
        return SimpleNamespace(pk=7, status=status)
    monkeypatch.setattr(services_registration_helpers, "_existing_registration", existing)
    event = SimpleNamespace(pk=3, makerspace_id=1)
    assert transfer_recipient.email_taken(event, SimpleNamespace(email=" Ada@Example.test ")) is taken
    assert asked == {"email": "ada@example.test", "lock": False}

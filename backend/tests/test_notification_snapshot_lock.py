"""A message stored with the change takes the strong space lock at once, never the weak one first.

Two events of one space that both hold the weak lock and then ask for the strong one wait for each other forever."""
import pytest

from apps.integrations import notification_legacy, notify
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("stored", [True, False])
def test_the_first_lock_is_as_strong_as_the_transaction_needs(monkeypatch, settings, stored):
    settings.PII_ENCRYPTION_ENABLED = False  # with encryption on every one of these locks is the strong one
    space = make_space("snapshot-lock")
    strong, lock = [], notification_legacy.lock_makerspaces

    def seen(ids, **options):
        strong.append(options.get("serialize", False))
        return lock(ids, **options)

    monkeypatch.setattr(notification_legacy, "lock_makerspaces", seen)
    result = notify.notify_lifecycle(space, feature="events", event="application_stage_advanced",
                                     build=lambda: notify.LifecyclePayload(text="Application #1"),
                                     snapshot_on_schedule=stored)
    assert result.scheduled
    assert strong == ([True, True] if stored else [False])

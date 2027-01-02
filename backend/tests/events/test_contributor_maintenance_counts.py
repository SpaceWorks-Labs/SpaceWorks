"""The contributor sweep counts the ticket offers it sent again, not the spaces it looked at."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from apps.events import tasks_contributions, transfer_resend
from apps.events.contributions import models_notices, notifications as contribution
from apps.events.mentoring import models_queue, models_rounds, notifications as mentoring

pytestmark = pytest.mark.area_events


def _unavailable(space):
    raise TimeoutError("mail store")


@pytest.mark.parametrize("resend,processed,failed", [
    (lambda space: 0, 0, 0), (lambda space: 2, 2, 0), (_unavailable, 0, 1)], ids=["nothing", "two", "failed"])
def test_a_space_without_offers_to_send_adds_nothing_to_the_count(monkeypatch, resend, processed, failed):
    monkeypatch.setattr(transfer_resend, "resend_unsent_offers", resend)
    for module, name in ((models_queue, "EventHelpRequest"), (models_notices, "EventContributorNotice"),
                         (models_rounds, "MentorNotificationIntent")):
        monkeypatch.setattr(module, name, MagicMock())
    for worker in (contribution, mentoring):
        monkeypatch.setattr(worker, "candidates", MagicMock())
    monkeypatch.setattr(tasks_contributions.rotation, "take", lambda *_, **_more: [])
    resend.__name__ = "resend_unsent_offers"
    counts = {"processed": 0, "failed": 0, "skipped": 0}
    tasks_contributions.maintain_tenant(SimpleNamespace(pk=1), counts)
    assert counts == {"processed": processed, "failed": failed, "skipped": 0}

"""FIX-906 (D03 round 9): a fan-out job outcome is written on the envelope as it is now, and only by the attempt that owns it."""
from uuid import uuid4

import pytest

from apps.accounts.models import User
from apps.integrations import fanout_jobs
from apps.integrations.models_contract import NotificationEnvelope
from tests.l3_local.helpers import card_space

pytestmark = pytest.mark.django_db


def _envelope(started_at):
    space = card_space(f"fix906-fanout-{uuid4().hex[:6]}")
    recipient = User.objects.create_user(username=f"u{uuid4().hex[:8]}", password="x" * 14)
    envelope = NotificationEnvelope.objects.create(
        makerspace=space, recipient=recipient, feature="hardware_requests", event="accepted", audience="member",
        source_kind="hardware_requests.lifecycle", source_id="1", dedup_key=uuid4().hex, message_body="x",
        context={"fanout": {"fn": "a.b", "args": [], "kwargs": {}, "state": "started", "attempts": 1,
                            "started_at": started_at}})
    return envelope


def test_the_owning_attempt_records_its_outcome(monkeypatch):
    monkeypatch.setattr("apps.integrations.operation_failure_hooks.fanout", lambda envelope: None)
    envelope = _envelope("t1")
    fanout_jobs._save(envelope, state="done")
    stored = NotificationEnvelope.objects.get(pk=envelope.pk)
    assert stored.context["fanout"]["state"] == "done" and stored.processed_at is not None


def test_an_attempt_that_was_taken_over_cannot_overwrite_its_successor(monkeypatch):
    monkeypatch.setattr("apps.integrations.operation_failure_hooks.fanout", lambda envelope: None)
    envelope = _envelope("t1")
    successor = NotificationEnvelope.objects.get(pk=envelope.pk)
    successor.context = {"fanout": {**successor.context["fanout"], "started_at": "t2", "attempts": 2}}
    successor.save(update_fields=["context"])
    fanout_jobs._save(envelope, state="dead", error="boom")  # the slow first attempt reports late
    stored = NotificationEnvelope.objects.get(pk=envelope.pk)
    assert stored.context["fanout"]["state"] == "started" and stored.context["fanout"]["started_at"] == "t2"
    assert stored.processed_at is None

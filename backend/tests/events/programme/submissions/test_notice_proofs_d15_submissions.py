"""D15 (decision 626): submission notices `withdraw`, `lock` and `amend` reach each active team member once per transition.

Drives the real submission command through the boundary fixture of the snapshot workflow tests, then reads the durable
envelopes. A refused or replayed command adds none.
"""
from datetime import timedelta
from uuid import uuid4

import pytest

from apps.events.submissions.errors import SubmissionError
from apps.events.submissions.models_projects import HackathonSubmission
from apps.integrations.models_contract import NotificationEnvelope

from .test_snapshot_workflow import domain, draft, execute  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.area_events, pytest.mark.area_notifications]


def receipts(key):
    project = HackathonSubmission.objects.get()
    return list(NotificationEnvelope.objects.filter(source_kind="events.submission", source_id=str(project.pk),
        event=key).values_list("event", "recipient_id"))


def test_withdrawing_tells_the_team_once_and_a_replay_or_second_withdraw_none(domain):
    user = domain[0]
    submitted = execute(domain, "submit", draft(domain)["version"])
    assert receipts("withdraw") == []
    operation = str(uuid4())
    execute(domain, "withdraw", submitted["version"], operation_id=operation)
    assert receipts("withdraw") == [("withdraw", user.pk)]
    execute(domain, "withdraw", submitted["version"], operation_id=operation)  # replay of the same operation
    assert receipts("withdraw") == [("withdraw", user.pk)]
    execute(domain, "withdraw", submitted["version"] + 1)  # already withdrawn: answered, nothing re-sent
    assert receipts("withdraw") == [("withdraw", user.pk)]


def test_locking_after_the_deadline_tells_the_team_once_and_an_early_lock_none(domain):
    user, event, _, _ = domain
    submitted = execute(domain, "submit", draft(domain)["version"])
    with pytest.raises(SubmissionError) as early:
        execute(domain, "lock", submitted["version"])
    assert early.value.code == "invalid_transition"
    assert receipts("lock") == []
    after = event.ends_at + timedelta(hours=1)
    execute(domain, "lock", submitted["version"], now=after)
    assert receipts("lock") == [("lock", user.pk)]
    with pytest.raises(SubmissionError) as again:  # the project is locked now, so a second lock is refused
        execute(domain, "lock", submitted["version"] + 1, now=after)
    assert again.value.code == "invalid_transition"
    assert receipts("lock") == [("lock", user.pk)]


def test_an_amendment_tells_the_team_once_when_the_receipt_switch_is_on_and_a_reasonless_one_none(domain, monkeypatch):
    user = domain[0]
    monkeypatch.setattr("apps.events.judging.options.option", lambda event_id, key, *args, **kwargs: True)
    submitted = execute(domain, "submit", draft(domain)["version"])
    with pytest.raises(SubmissionError) as refused:
        execute(domain, "amend", submitted["version"], {"patch": {"title": "A corrected title"}})
    assert refused.value.code == "amendment_reason_required"
    assert receipts("amend") == []
    execute(domain, "amend", submitted["version"], {"reason": "Fix a typo", "patch": {"title": "A corrected title"}})
    assert receipts("amend") == [("amend", user.pk)]

"""B21 F3/F4: a waiting technician message is not a failure, and no provider is called under a lock."""

import socket
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.error import HTTPError, URLError

import pytest
from django.db import transaction
from django.utils import timezone

from apps.integrations.fanout_attempt import job_transaction
from apps.integrations.messaging.transport import SendResult
from apps.integrations.models_email import EmailLog
from apps.integrations.smtp_validation import sanitize_email_error
from apps.maintenance.repairs import channels, dispatch


# --- no database --------------------------------------------------------------------------------------

@pytest.mark.parametrize("status,expected", [
    ("pending", (False, True, "")), ("sending", (False, True, "")), ("sent", (True, False, "")),
    ("failed", (False, False, "email_not_sent")), ("skipped", (False, False, "email_not_sent")),
])
def test_only_a_refused_or_failed_mail_counts_as_failed(status, expected):
    outcome = channels._mail_outcome(SimpleNamespace(pk=5, status=status, Status=EmailLog.Status, error=""))
    assert (outcome.delivered, outcome.queued, outcome.failure_code) == expected
    assert outcome.message_id == "email:5"


def test_the_send_job_runs_without_a_surrounding_transaction():
    assert not hasattr(job_transaction(dispatch.send_rows), "savepoint")
    # The old one-step job only plans and queues, so it stays inside the job's transaction.
    assert isinstance(job_transaction(dispatch.send_planned), transaction.Atomic)


def test_an_answer_during_a_freeze_is_kept_and_recorded_later_without_a_second_send(monkeypatch):
    from contextlib import nullcontext

    from django.core.cache import cache

    from apps.integrations import broadcasts_worker
    from apps.maintenance.repairs import dispatch_sweep

    cache.clear()
    row = SimpleNamespace(pk=7, status="sending", sent_by=None, contact=SimpleNamespace(), channel="sms",
                          contact_id=1, issue_id=2, issue=SimpleNamespace(makerspace=None, makerspace_id=3, title="t"))
    send = Mock(return_value=channels.Outcome(True, "", "SM1"))
    monkeypatch.setattr(dispatch, "_claim", lambda *_: row)
    monkeypatch.setattr(dispatch, "message", lambda *_: "m")
    monkeypatch.setattr(dispatch.channels, "send", send)
    monkeypatch.setattr(dispatch, "closing_receipt", lambda _pk: nullcontext(SimpleNamespace(space=None)))
    monkeypatch.setattr(dispatch.audit, "record", Mock())
    dispatch.send_rows(SimpleNamespace(pk=2, makerspace_id=3), [7])

    recorded = Mock()
    monkeypatch.setattr(broadcasts_worker, "recovery_rows", lambda *_a: [row])
    monkeypatch.setattr(broadcasts_worker, "recover_for_tenant", recorded)
    dispatch_sweep._record_kept_answers(timezone.now(), {"skipped": 0})

    assert recorded.call_args.kwargs["args"] == (row, ("delivered", "", "SM1"))
    send.assert_called_once()


def test_the_mail_outbox_reports_back_to_the_dispatch_row():
    from apps.integrations.delivery_sources import SOURCES
    source = SOURCES[channels.MAIL_SOURCE]
    assert source.finished is channels._mail_finished and source.digestible is False


@pytest.mark.parametrize("result,status", [
    (SendResult(error_code="ambiguous_timeout", ambiguous=True), "sending"),
    (SendResult(error_code="http_503"), "sending"),
    (SendResult(error_code="connection_failed", retryable=True), "failed"),
    (SendResult(error_code="21211", permanent=True), "failed"),
    (SendResult(message_id="SM1"), "delivered"),
])
def test_a_chat_time_out_is_not_confirmed_and_a_refusal_is_failed(monkeypatch, result, status):
    monkeypatch.setattr(channels, "module_enabled", lambda *_: True)
    monkeypatch.setattr("apps.integrations.messaging.resolver.resolve_sender", lambda *_: object())
    monkeypatch.setattr("apps.integrations.messaging.transport.send_message", lambda *_a, **_k: result)
    outcome = channels.send(SimpleNamespace(pk=1), SimpleNamespace(phone="+123"), "sms", "s", "t", "ref")
    assert channels.status_of(outcome) == status


@pytest.mark.parametrize("error,status", [
    (TimeoutError("read"), "sending"), (URLError(TimeoutError("read")), "sending"),
    (HTTPError("u", 502, "bad gateway", None, None), "sending"),
    (HTTPError("u", 403, "blocked by the user", None, None), "failed"),
    (URLError(ConnectionRefusedError()), "failed"), (URLError(socket.gaierror()), "failed"),
])
def test_a_telegram_time_out_is_not_confirmed(monkeypatch, error, status):
    from apps.integrations import telegram
    monkeypatch.setattr(channels, "module_enabled", lambda *_: True)
    monkeypatch.setattr(telegram, "resolve_bot_token", lambda *_: "token")
    monkeypatch.setattr(telegram, "resolve_chat_id", lambda *_: "5")
    monkeypatch.setattr(telegram.urllib_request, "urlopen", Mock(side_effect=error))
    outcome = channels.send(SimpleNamespace(pk=1), SimpleNamespace(telegram_chat_id="5"), "telegram", "s", "t", "ref")
    assert channels.status_of(outcome) == status


def test_a_mail_time_out_is_not_confirmed():
    log = SimpleNamespace(pk=5, status="failed", Status=EmailLog.Status, error=sanitize_email_error(TimeoutError()))
    assert channels.status_of(channels._mail_outcome(log)) == "sending"


@pytest.mark.parametrize("status,code,asks", [
    ("queued", "", True), ("sending", "", True), ("failed", "email_pending", True),
    ("failed", "not_sent", False), ("delivered", "", False)])
def test_sending_again_asks_while_the_last_one_may_arrive(status, code, asks):
    assert dispatch.may_have_arrived(SimpleNamespace(status=status, failure_code=code)) is asks
    assert dispatch.may_have_arrived(None) is False


@pytest.mark.parametrize("attempts,status,queued", [(1, "queued", 1), (2, "sending", 0)])
def test_an_old_one_step_job_sends_nothing_itself(monkeypatch, attempts, status, queued):
    """The first try hands over to the new job; a later try may follow a send the old code made, so a person decides."""
    from apps.integrations import fanout_jobs
    from apps.integrations.fanout_attempt import attempt
    issue = SimpleNamespace(pk=3, makerspace="space")
    plan, enqueue = Mock(return_value=(issue, [8])), Mock()
    monkeypatch.setattr(dispatch, "_plan_rows", plan)
    monkeypatch.setattr(fanout_jobs, "enqueue_job", enqueue)
    monkeypatch.setattr(channels, "send", Mock(side_effect=AssertionError("sent inside the old job")))
    with attempt(41, {"attempts": attempts}):
        dispatch.send_planned("actor", issue, contact_ids=[1], note="n")
    assert plan.call_args.kwargs["status"] == status
    assert enqueue.call_count == queued
    if queued:
        assert enqueue.call_args.args[1] in fanout_jobs.REGISTRY and enqueue.call_args.kwargs["key"] == "planned:41"


# --- PostgreSQL ---------------------------------------------------------------------------------------

def _planned(slug, **contact_fields):
    from tests.maintenance.l16_helpers import external, world
    from tests.maintenance.test_l16_dispatch_money import opened
    w = world(slug)
    issue, contact = opened(w), external(w, **contact_fields)
    return w, *dispatch._plan_rows(w.manager, issue, contact_ids=[contact.pk], channel_names=["email"])


@pytest.mark.django_db(transaction=True)
def test_providers_are_called_with_no_transaction_open_and_never_twice(monkeypatch):
    from apps.maintenance.models import TechnicianDispatch
    _w, issue, ids = _planned("b21-lock")
    seen = []

    def provider(*_args, **_kwargs):
        seen.append(transaction.get_connection().in_atomic_block)
        raise KeyboardInterrupt  # the worker dies after the message left

    monkeypatch.setattr(channels, "send", provider)
    with pytest.raises(KeyboardInterrupt):
        dispatch.send_rows(issue, ids)
    again = Mock()
    monkeypatch.setattr(channels, "send", again)
    dispatch.send_rows(issue, ids)
    assert seen == [False]
    again.assert_not_called()
    assert TechnicianDispatch.objects.get(pk=ids[0]).status == "sending"


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("final,shown", [("sent", "delivered"), ("failed", "failed"), ("skipped", "failed")])
def test_the_final_mail_answer_replaces_waiting(monkeypatch, final, shown):
    from apps.maintenance.models import TechnicianDispatch
    monkeypatch.setattr("apps.integrations.dispatch_outbox._enqueue", Mock())
    _w, issue, ids = _planned("b21-mail")
    dispatch.send_rows(issue, ids)
    row = TechnicianDispatch.objects.get(pk=ids[0])
    assert (row.status, row.failure_code) == ("queued", "")
    log = EmailLog.objects.get(source_kind=channels.MAIL_SOURCE, source_id=row.pk)
    log.status = final
    channels._mail_finished(log)
    row.refresh_from_db()
    assert row.status == shown


@pytest.mark.django_db(transaction=True)
def test_a_closed_issue_or_withdrawn_consent_stops_a_waiting_send(monkeypatch):
    from apps.maintenance.models import TechnicianDispatch
    _w, issue, ids = _planned("b21-closed")
    type(issue).objects.filter(pk=issue.pk).update(state="fixed")
    sent = Mock()
    monkeypatch.setattr(channels, "send", sent)
    dispatch.send_rows(issue, ids)
    sent.assert_not_called()
    row = TechnicianDispatch.objects.get(pk=ids[0])
    assert (row.status, row.failure_code) == ("failed", "issue_not_open")


@pytest.mark.django_db(transaction=True)
def test_only_a_message_that_never_left_is_given_up(monkeypatch):
    from apps.audit.models import AuditLog
    from apps.maintenance.models import TechnicianDispatch
    from apps.maintenance.repairs.dispatch_sweep import fail_unsent_messages
    _w, issue, (waiting,) = _planned("b21-sweep")
    original = TechnicianDispatch.objects.get(pk=waiting)
    rows = {name: TechnicianDispatch.objects.create(issue=issue, contact=original.contact, channel="email", **fields).pk
            for name, fields in {"claimed": {"status": "sending"},
                                 "in_outbox": {"status": "queued", "provider_message_id": "email:4"}}.items()}
    fail_unsent_messages()
    assert TechnicianDispatch.objects.get(pk=waiting).status == "queued"  # still within the job's retries
    fail_unsent_messages(now=timezone.now() + timedelta(hours=2))
    row = TechnicianDispatch.objects.get(pk=waiting)
    assert (row.status, row.failure_code) == ("failed", "not_sent")
    assert TechnicianDispatch.objects.get(pk=rows["claimed"]).status == "sending"
    assert TechnicianDispatch.objects.get(pk=rows["in_outbox"]).status == "queued"
    assert AuditLog.objects.filter(action="dispatch.not_sent").count() == 1
    provider = Mock()
    monkeypatch.setattr(channels, "send", provider)
    dispatch.send_rows(issue, [waiting])  # the job arrives after all
    provider.assert_not_called()


@pytest.mark.django_db(transaction=True)
def test_a_second_send_is_refused_until_somebody_decides(monkeypatch):
    from apps.maintenance.models import TechnicianDispatch
    from apps.maintenance.repairs.errors import RepairsError
    w, issue, (first,) = _planned("b21-again")
    contact = TechnicianDispatch.objects.get(pk=first).contact_id
    with pytest.raises(RepairsError) as refused:
        dispatch._plan_rows(w.manager, issue, contact_ids=[contact], channel_names=["email"])
    assert refused.value.detail["code"] == "send_may_repeat"
    assert TechnicianDispatch.objects.filter(issue=issue).count() == 1
    dispatch._plan_rows(w.manager, issue, contact_ids=[contact], channel_names=["email"], send_again=True)
    assert TechnicianDispatch.objects.filter(issue=issue).count() == 2


@pytest.mark.django_db(transaction=True)
def test_an_old_job_run_twice_sends_once_per_contact_and_channel(monkeypatch):
    from apps.integrations.fanout_jobs import enqueue_job, run
    from apps.integrations.models_contract import NotificationEnvelope
    from apps.maintenance.models import TechnicianDispatch
    from tests.maintenance.l16_helpers import external, world
    from tests.maintenance.test_l16_dispatch_money import opened
    monkeypatch.setattr("apps.integrations.notification_outbox.enqueue", Mock())
    provider = Mock(return_value=channels.Outcome(True, "", "m1"))
    monkeypatch.setattr(channels, "send", provider)
    w = world("b21-legacy")
    issue, contact = opened(w), external(w)
    name = f"{dispatch.send_planned.__module__}.send_planned"
    old = enqueue_job(w.space, name, (w.manager, issue), {"contact_ids": [contact.pk], "channel_names": ["email"]},
                      feature="maintenance", event="repair_dispatch", key="old", subject_index=1)
    assert run(old) is True
    assert run(NotificationEnvelope.objects.get(pk=old.pk)) is False
    provider.assert_not_called()
    follow_up = NotificationEnvelope.objects.get(dedup_key__startswith=f"fanout:{dispatch.send_rows.__module__}.send_rows")
    run(follow_up)
    run(NotificationEnvelope.objects.get(pk=follow_up.pk))
    assert provider.call_count == 1
    assert TechnicianDispatch.objects.get(issue=issue).status == "delivered"


@pytest.mark.parametrize("claimed,told", [(1, 1), (0, 0)])
def test_a_given_up_message_is_told_once_after_commit(monkeypatch, claimed, told):
    from contextlib import nullcontext

    from apps.maintenance.repairs import dispatch_sweep

    issue = SimpleNamespace(pk=2, makerspace=None)
    after_commit = []
    monkeypatch.setattr(dispatch_sweep.transaction, "atomic", nullcontext)
    monkeypatch.setattr(dispatch_sweep.transaction, "on_commit", lambda function, robust=False: after_commit.append(function))
    monkeypatch.setattr(dispatch_sweep.history, "lock", lambda _issue: issue)
    rows = SimpleNamespace(filter=lambda **_: SimpleNamespace(update=lambda **_: claimed))
    monkeypatch.setattr(dispatch_sweep, "_unsent", lambda _cutoff: rows)
    monkeypatch.setattr(dispatch_sweep.audit, "record", Mock())
    notice = Mock()
    monkeypatch.setattr(dispatch_sweep, "_tell_not_sent", notice)
    dispatch_sweep._give_up(SimpleNamespace(pk=7, issue=issue), timezone.now())
    assert not notice.called and len(after_commit) == told
    for function in after_commit:
        function()
    assert [call.args for call in notice.call_args_list] == [(issue,)] * told

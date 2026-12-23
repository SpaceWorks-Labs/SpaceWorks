"""B21 F3/F4: a waiting technician message is not a failure, and no provider is called under a lock."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.db import transaction

from apps.integrations.fanout_attempt import job_transaction
from apps.integrations.models_email import EmailLog
from apps.maintenance.repairs import channels, dispatch


# --- no database --------------------------------------------------------------------------------------

@pytest.mark.parametrize("status,expected", [
    ("pending", (False, True, "")), ("sending", (False, True, "")), ("sent", (True, False, "")),
    ("failed", (False, False, "email_not_sent")), ("skipped", (False, False, "email_not_sent")),
])
def test_only_a_refused_or_failed_mail_counts_as_failed(status, expected):
    outcome = channels._mail_outcome(SimpleNamespace(pk=5, status=status, Status=EmailLog.Status))
    assert (outcome.delivered, outcome.queued, outcome.failure_code) == expected
    assert outcome.message_id == "email:5"


def test_the_send_job_runs_without_a_surrounding_transaction():
    assert not hasattr(job_transaction(dispatch.send_rows), "savepoint")
    assert not hasattr(job_transaction(dispatch.send_planned), "savepoint")
    assert isinstance(job_transaction(lambda: None), transaction.Atomic)


def test_the_mail_outbox_reports_back_to_the_dispatch_row():
    from apps.integrations.delivery_sources import SOURCES
    source = SOURCES[channels.MAIL_SOURCE]
    assert source.finished is channels._mail_finished and source.digestible is False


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

"""A row whose worker stopped before the send goes out once, or is closed with a reason (database-free)."""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.integrations import stale_pending
from apps.integrations.models import EmailLog, NotificationDeliveryLog

HOUR = timedelta(hours=1)


def _row(model=EmailLog, *, age=HOUR, idle=HOUR, **values):
    now = timezone.now()
    row = model(status="pending", text_body="hello", **values)
    row.created_at, row.updated_at = now - age, now - idle
    return row


@pytest.mark.parametrize("values,stale", [
    ({}, True),
    ({"idle": timedelta(minutes=19)}, False),
    ({"error": "deferred:quiet_hours"}, False),
    ({"email_retry_at": timezone.now() + 365 * 24 * HOUR}, False),  # built at collection: far, so a long run stays before it
    ({"email_retry_at": timezone.now() - HOUR}, True),
])
def test_only_a_waiting_row_nobody_holds_back_is_stale(values, stale):
    assert stale_pending.is_stale(_row(**values)) is stale


@pytest.mark.parametrize("status", ["sending", "sent", "failed", "skipped"])
def test_a_row_that_may_have_left_is_never_stale(status):
    row = _row()
    row.status = status
    assert not stale_pending.is_stale(row)


@pytest.mark.parametrize("model,values,hours,late", [
    (EmailLog, {}, 5, False), (EmailLog, {}, 7, True),
    (EmailLog, {"event": "return_reminder"}, 5, False), (EmailLog, {"event": "return_reminder"}, 7, True),
    (NotificationDeliveryLog, {}, 5, False), (NotificationDeliveryLog, {}, 7, True),
])
def test_each_kind_has_its_own_age_limit(model, values, hours, late):
    assert stale_pending.too_late(_row(model, age=hours * HOUR, **values)) is late


def test_an_invitation_may_still_go_after_days(monkeypatch):
    monkeypatch.setattr(stale_pending, "has_retry_content", lambda log: True)
    assert not stale_pending.too_late(_row(source_kind="id_programmes.invite", age=6 * 24 * HOUR))
    assert stale_pending.too_late(_row(source_kind="id_programmes.invite", age=8 * 24 * HOUR))


def test_a_code_or_link_that_was_never_stored_is_not_sent_late():
    row = _row(age=timedelta(minutes=30))
    row.text_body = row.html_body = ""
    assert stale_pending.too_late(row)


class _Rows(list):
    def values_list(self, *args, **kwargs):
        return [row.pk for row in self]


@pytest.fixture
def waiting(monkeypatch):
    """``recover`` over fixed rows; returns what was sent and what was closed."""
    from apps.integrations import notification_cutover
    from apps.integrations.mail_providers import budget_config

    from apps.operations import notifications_p2_alerts

    rows, calls = {EmailLog: _Rows(), NotificationDeliveryLog: _Rows()}, SimpleNamespace(sent=[], closed=[], told=[])
    monkeypatch.setattr(notification_cutover, "state",
                        lambda *_rest: SimpleNamespace(activated_at=timezone.now() - 30 * 24 * HOUR))
    monkeypatch.setattr(notifications_p2_alerts, "notify_not_sent",
                        lambda log, count: calls.told.append((log.makerspace_id, log.pk, count)))
    monkeypatch.setattr(budget_config, "free_profile", lambda: False)
    monkeypatch.setattr(notification_cutover, "sending_allowed", lambda: True)
    monkeypatch.setattr(stale_pending, "_rows", lambda model, now: rows[model])
    for model in rows:
        monkeypatch.setattr(model, "objects", SimpleNamespace(filter=lambda pk, found=rows[model]: SimpleNamespace(
            first=lambda: next((row for row in found if row.pk == pk), None))))
    monkeypatch.setattr(stale_pending, "send_again", lambda log: calls.sent.append(log.pk) or True)
    monkeypatch.setattr(stale_pending, "close", lambda log: calls.closed.append(log.pk) or True)
    return rows, calls


def test_mail_and_chat_go_out_and_old_rows_are_closed(waiting):
    rows, calls = waiting
    rows[EmailLog] += [_row(pk=1), _row(pk=2, age=90 * 24 * HOUR)]
    rows[NotificationDeliveryLog] += [_row(NotificationDeliveryLog, pk=3), _row(NotificationDeliveryLog, pk=4, age=7 * HOUR)]
    assert stale_pending.recover() == {"sent": 2, "closed": 2, "refused": 0}
    assert (calls.sent, calls.closed) == ([1, 3], [2, 4])


def test_a_refused_row_does_not_stop_the_next_one_and_the_limit_holds(waiting, monkeypatch):
    rows, calls = waiting
    rows[EmailLog] += [_row(pk=pk) for pk in (1, 2, 3, 4)]

    def send(log):
        if log.pk == 1:
            raise RuntimeError("paused space")
        calls.sent.append(log.pk)
        return True

    monkeypatch.setattr(stale_pending, "send_again", send)
    assert stale_pending.recover(limit=2) == {"sent": 2, "closed": 0, "refused": 1}
    assert calls.sent == [2, 3]


def test_the_free_profile_keeps_its_own_drain(waiting, monkeypatch):
    from apps.integrations.mail_providers import budget_config

    rows, calls = waiting
    rows[EmailLog].append(_row(pk=1))
    monkeypatch.setattr(budget_config, "free_profile", lambda: True)
    assert not any(stale_pending.recover().values()) and not calls.sent


def test_a_chat_row_gets_a_new_token_and_the_ordinary_task(monkeypatch):
    from apps.integrations import dispatch_channels

    row, saved, sent = _row(NotificationDeliveryLog, pk=7, lease_token="old"), [], []
    monkeypatch.setattr(row, "save", lambda update_fields: saved.append(update_fields))
    monkeypatch.setattr(stale_pending.transaction, "atomic", lambda: nullcontext())
    monkeypatch.setattr(stale_pending.transaction, "on_commit", lambda run, robust: run())
    monkeypatch.setattr(stale_pending, "_locked", lambda log: row)
    monkeypatch.setattr(dispatch_channels, "_enqueue_notification", sent.append)
    assert stale_pending.send_again(row)
    assert sent == [7] and row.lease_token != "old" and "lease_token" in saved[0]
    monkeypatch.setattr(stale_pending, "_locked", lambda log: None)  # another worker took it meanwhile
    assert not stale_pending.send_again(row) and sent == [7]


DAY = 24 * HOUR


def _starts(ahead):
    return {"source_metadata": {"starts_at": (timezone.now() + ahead).isoformat()}}


def _booked(ahead):
    return {"source_kind": "bookings.guest_mailbox", "event": "confirmed", **_starts(ahead)}


@pytest.mark.parametrize("values,days,late", [
    ({"event": "document_issued"}, 6, False), ({"event": "document_issued"}, 8, True),
    ({"event": "payment_received"}, 6, False), ({"event": "refund_request_declined"}, 6, False),
    ({"source_kind": "accounts.authority_change"}, 6, False),
    (_booked(DAY), 6, False), (_booked(-HOUR), 1, True),
    ({**_booked(DAY), "event": "reminder"}, 1, True),
    ({**_booked(DAY), "source_metadata": {"starts_at": "soon"}}, 1, True),
    ({"event": "confirmed", **_starts(DAY)}, 1, True),  # nothing checks that it still stands
    ({"source_metadata": {"receipt_id": 1}}, 1, True),  # an audit receipt says nothing about the message
    ({"event": "hosting_invoice_due_soon"}, 1, True),
])
def test_mail_that_stays_true_may_go_for_seven_days(values, days, late):
    assert stale_pending.too_late(_row(age=days * DAY, **values)) is late


def test_staff_get_one_summary_per_space_and_none_for_rows_from_before_the_update(waiting):
    rows, calls = waiting
    rows[EmailLog] += [_row(pk=1, makerspace_id=4, age=9 * DAY), _row(pk=2, makerspace_id=4, age=9 * DAY),
                       _row(pk=3, makerspace_id=5, age=9 * DAY), _row(pk=4, makerspace_id=5, age=40 * DAY),
                       _row(pk=5, age=9 * DAY), _row(pk=6, makerspace_id=6, event="email.failed", age=9 * DAY),
                       _row(pk=7, makerspace_id=7)]
    assert stale_pending.recover()["closed"] == 6
    assert calls.told == [(4, 1, 2), (5, 3, 1)]


def test_a_tried_row_does_not_head_or_join_the_summary(waiting):
    rows, calls = waiting
    rows[EmailLog] += [_row(pk=1, makerspace_id=4, attempts=1, age=9 * DAY),
                       _row(pk=2, makerspace_id=4, age=9 * DAY)]
    assert stale_pending.recover()["closed"] == 2
    assert calls.told == [(4, 2, 1)]


def test_a_stopped_pass_still_tells_about_what_it_closed(waiting, monkeypatch):
    from apps.operations.cloud_jobs.contracts import BudgetExpired

    rows, calls = waiting
    rows[EmailLog] += [_row(pk=1, makerspace_id=4, age=9 * DAY), _row(pk=2, makerspace_id=4)]

    def stop(log):
        raise BudgetExpired

    monkeypatch.setattr(stale_pending, "send_again", stop)
    with pytest.raises(BudgetExpired):
        stale_pending.recover()
    assert calls.told == [(4, 1, 1)]


@pytest.mark.parametrize("attempts,error,reason,eligible", [
    (0, stale_pending.NOT_SENT_IN_TIME, "not_sent", True),
    (0, stale_pending.NOT_SENT_IN_TIME, "first_failure", False),
    (1, "smtp down", "first_failure", True),
    (0, "smtp down", "first_failure", False),
])
def test_the_alert_of_a_closed_row_is_still_valid_when_it_is_sent(monkeypatch, attempts, error, reason, eligible):
    from apps.operations import notifications_p2_alerts as alerts

    row = _row(pk=9, attempts=attempts, error=error)
    row.status = "failed"
    monkeypatch.setattr(alerts, "scoped", lambda model, space: SimpleNamespace(
        filter=lambda pk: SimpleNamespace(first=lambda: row)))
    envelope = SimpleNamespace(makerspace_id=4, source_id=9, audience="staff", event="email.failed",
                               revision=alerts.revision(9, reason))
    assert alerts.failure_eligible(envelope) is eligible


@pytest.mark.parametrize("status,attempts,error,never", [
    ("pending", 0, "", True), ("failed", 0, stale_pending.NOT_SENT_IN_TIME, True),
    ("sending", 0, "", False), ("failed", 1, "timeout", False)])
def test_a_security_alert_that_never_left_is_tried_again(status, attempts, error, never):
    from apps.accounts.security_alert_delivery import _never_left

    row = _row(attempts=attempts, error=error)
    row.status = status
    assert _never_left(row) is never and not _never_left(None)


def test_a_new_kind_is_short_until_somebody_lists_it_with_a_reason():
    new = _row(age=7 * HOUR, source_kind="some.new_source", event="some_new_event", **_starts(DAY))
    assert stale_pending.too_late(new)
    assert all(reason.strip() for reason in stale_pending.LASTING.values())
    assert set(stale_pending.LASTING) == {  # adding a kind is a decision: it needs a recheck or a fact that stays
        "document_issued", "payments.document", "payment_received", "refund_issued", "refund_request_approved",
        "refund_request_declined", "hosting_invoice_issued", "hosting_invoice_overdue", "hosting_invoice_paid",
        "hosting_invoice_voided", "hosting_invoice_payment_failed", "accounts.authority_change", "accounts.platform_authority",
        "accounts.security_notice", "payments.account_changed",
        "organization.authority_operational", "id_programmes.invite", "events.ticket_claim", "event_invitation"}
    assert stale_pending.BOOKED == {"bookings.guest_mailbox"}

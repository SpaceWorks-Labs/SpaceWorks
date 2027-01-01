"""An interrupted security notice without a link or code is written again while it is true (decision 2404).

Database-free: the account lookup and the mail writer are stand-ins."""
import contextlib
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import dateformat, timezone, translation

from apps.accounts import account_merge_mail, email_change_mail as change, superadmin_recovery
from apps.accounts.account_purge_scrub import scrub_email_logs
from apps.accounts.models import User
from apps.accounts.security_alert_delivery import NOTICE_SOURCE, notice_source, prepare_notice
from apps.integrations import notification_cutover, stale_pending, tasks_transient, transient_mail
from apps.integrations.delivery_content import content
from apps.integrations.delivery_sources import SOURCES, has_retry_content
from apps.integrations.models import EmailLog
from apps.tenant_migration import task_gate


def _account(monkeypatch, *, email="now@example.test", deleting=False, found=True, links=("old@example.test",)):
    user = User(pk=7, username="root2", email=email,
                deletion_requested_at=timezone.now() if deleting else None)
    monkeypatch.setattr(User.objects, "filter",
                        lambda **kwargs: SimpleNamespace(first=lambda: user if found else None))
    monkeypatch.setattr("apps.accounts.email_change_undo._links", lambda _user, _now: SimpleNamespace(
        filter=lambda previous_email: SimpleNamespace(exists=lambda: previous_email in links)))
    monkeypatch.setattr("apps.backup.operator_notice.superadmin_emails", lambda: ["Admin@example.test"])
    return user


def _row(notice, to="old@example.test", **values):
    return EmailLog(**{"to_email": to, "subject": "kept subject", "created_at": timezone.now() - timedelta(days=3),
                       **notice_source(7, notice), **values})


def test_the_log_keeps_only_the_account_and_which_notice_it_was():
    assert notice_source(7, change.UNDONE) == {
        "source_kind": NOTICE_SOURCE, "source_id": "7", "source_metadata": {"notice": change.UNDONE}}


def test_an_interrupted_notice_may_go_late():
    row = _row(change.UNDONE)
    assert NOTICE_SOURCE in SOURCES and has_retry_content(row)
    assert stale_pending.too_late(row) is False
    row.created_at -= timedelta(days=5)
    assert stale_pending.too_late(row) is True


@pytest.mark.parametrize("notice,to,account,sent", [
    (change.UNDONE, "old@example.test", {}, True),
    (change.UNDONE, "Now@example.test", {}, False),  # the address is the account's again
    (change.RETURNED, "old@example.test", {}, True),
    (change.UNPROVEN, "old@example.test", {}, True),
    (change.CONTROL_OLD, "old@example.test", {}, True),
    (change.CONTROL_NEW, "now@example.test", {}, True),
    (change.CONTROL_NEW, "old@example.test", {}, False),  # changed again since
    (change.DELETION, "old@example.test", {"deleting": True}, True),
    (change.DELETION, "old@example.test", {}, False),  # the deletion was taken back
    (change.DELETION, "old@example.test", {"deleting": True, "links": ()}, False),  # link used or expired
    (change.DELETION_OWN, "now@example.test", {"deleting": True}, True),
    (change.DELETION_OWN, "taker@example.test", {"deleting": True}, False),  # the account has left that address
    ("account_merged", "old@example.test", {}, True),
    ("account_merged", "old@example.test", {"found": False}, False),
    ("superadmin_recovered", "admin@example.test", {}, True),
    ("superadmin_recovered", "gone@example.test", {}, False),  # no superadmin any more
    ("unknown_notice", "old@example.test", {}, False),
    (change.UNDONE, "", {}, False),  # encrypted platform mail stores no address
])
def test_a_notice_is_sent_late_only_while_it_is_true(monkeypatch, notice, to, account, sent):
    _account(monkeypatch, **account)
    row = _row(notice, to=to)
    assert prepare_notice(row) is sent
    if sent:
        rendered = content(row)
        assert rendered.to_email == to and rendered.subject != "kept subject" and rendered.text_body
        assert row.text_body == ""  # nothing is written back into the stored row


def test_the_rebuilt_texts_are_the_ones_first_sent(monkeypatch):
    user = _account(monkeypatch, deleting=True)
    merged = _row("account_merged")
    assert prepare_notice(merged)
    subject, body = account_merge_mail.linked_notice()
    when = "When: " + dateformat.format(timezone.localtime(merged.created_at), "j M Y, H:i e")
    assert (content(merged).subject, content(merged).text_body) == (subject, f"{body}\n\n{when}")
    recovered = _row("superadmin_recovered", to="admin@example.test")
    assert prepare_notice(recovered)
    subject, body = superadmin_recovery.notice_text(user)
    when = "When: " + dateformat.format(timezone.localtime(recovered.created_at), "j M Y, H:i e")
    assert (content(recovered).subject, content(recovered).text_body) == (subject, f"{body}\n\n{when}")
    deletion = _row(change.DELETION)
    assert prepare_notice(deletion)
    assert (content(deletion).subject, content(deletion).text_body,
            content(deletion).html_body) == change.rebuilt_notice(user, change.DELETION, deletion.created_at)


def test_the_first_send_is_not_asked_again(monkeypatch):
    _account(monkeypatch, found=False)
    assert prepare_notice(_row("account_merged", text_body="written where it happened")) is True


def test_every_sender_names_its_notice(monkeypatch):
    sent = []
    monkeypatch.setattr("apps.integrations.dispatch.dispatch_email",
                        lambda **values: sent.append(values) or SimpleNamespace(status="sent"))
    monkeypatch.setattr("apps.backup.operator_notice.superadmin_emails", lambda: ["admin@example.test"])
    user = User(pk=7, username="root2", email="now@example.test")
    change.notice(user, "old@example.test", change.UNDONE)
    account_merge_mail.send_linked(["old@example.test"], user)
    superadmin_recovery.tell_superadmins(user)
    assert [(row["source_kind"], row["source_id"], row["source_metadata"]["notice"], row["persist_body"])
            for row in sent] == [(NOTICE_SOURCE, "7", change.UNDONE, False),
                                 (NOTICE_SOURCE, "7", "account_merged", False),
                                 (NOTICE_SOURCE, "7", "superadmin_recovered", False)]
    assert sent[1]["recipient_id"] == 7  # an erasure of the account clears the "accounts linked" row
    sent.clear()
    account_merge_mail.send_code("old@example.test", "123456", side="source")
    assert "source_kind" not in sent[0]  # a code is never written again


@pytest.mark.parametrize("source_kind,status,failed", [
    (NOTICE_SOURCE, "pending", False), (NOTICE_SOURCE, "sending", True),
    ("", "pending", True), ("accounts.sign_in_link", "pending", True),
])
def test_a_worker_that_comes_back_late_leaves_a_waiting_notice_to_the_sweep(monkeypatch, source_kind, status, failed):
    marked = []
    monkeypatch.setattr(task_gate.TenantGateTask, "__call__", lambda self, *a, **k: self.run(*a, **k))
    monkeypatch.setattr(notification_cutover, "boundary", contextlib.nullcontext)
    monkeypatch.setattr(notification_cutover, "sending_allowed", lambda: True)
    monkeypatch.setattr(tasks_transient, "record_worker_heartbeat", lambda: None)
    monkeypatch.setattr(transient_mail, "unseal", lambda sealed: None)  # the sealed text has expired
    monkeypatch.setattr(transient_mail, "fail_email", lambda log_id, error, **_more: marked.append(error))
    row = {"pk": 7, "source_kind": source_kind, "status": status}
    monkeypatch.setattr(EmailLog.objects, "filter", lambda **wanted: SimpleNamespace(
        exists=lambda: all(row[name] == value for name, value in wanted.items())))
    tasks_transient.deliver_transient_email_task.apply(args=(7, "sealed")).get(disable_sync_subtasks=False)
    assert marked == (["transient_payload_expired"] if failed else [])


@pytest.mark.parametrize("notice", ["account_merged", change.UNDONE, "superadmin_recovered"])
def test_a_retry_by_hand_keeps_the_seven_days(monkeypatch, notice):
    _account(monkeypatch)
    to = "admin@example.test" if notice == "superadmin_recovered" else "old@example.test"
    assert prepare_notice(_row(notice, to=to, created_at=timezone.now() - timedelta(days=8))) is False


def test_the_linked_notice_and_its_date_use_the_accounts_language(monkeypatch):
    user, asked, sent = _account(monkeypatch), [], []

    @contextlib.contextmanager
    def german(**kwargs):
        asked.append(kwargs.get("user"))
        with translation.override("de"):
            yield

    monkeypatch.setattr("config.locale_resolution.override_for", german)
    monkeypatch.setattr(account_merge_mail, "gettext", lambda text: f"{translation.get_language()}:{text}")
    monkeypatch.setattr("apps.accounts.security_alert_delivery.gettext",
                        lambda text: f"{translation.get_language()}:{text}")
    monkeypatch.setattr("apps.integrations.dispatch.dispatch_email",
                        lambda **values: sent.append(values) or SimpleNamespace(status="sent"))
    account_merge_mail.send_linked(["old@example.test"], user)
    row = _row("account_merged")
    assert prepare_notice(row)
    assert asked == [user, user]
    assert sent[0]["subject"].startswith("de:") and content(row).subject.startswith("de:")
    assert "\n\nde:When: " in content(row).text_body


def test_a_notice_without_an_address_is_closed_as_failed_not_handed_on():
    row = _row(change.UNDONE, to="", created_at=timezone.now())
    assert stale_pending.too_late(row) is True
    assert stale_pending.too_late(_row(change.UNDONE, created_at=timezone.now())) is False


def test_an_erasure_blanks_the_linked_row_of_the_other_address(monkeypatch):
    """The row names the remaining account as its recipient, so an address it never proved is cleared too."""
    saved = []
    log = SimpleNamespace(pk=1, save=lambda update_fields: saved.append(update_fields))

    class Rows:
        def values_list(self, *names):
            return SimpleNamespace(iterator=lambda: iter([(1, 7, "other@example.test", timezone.now())]))

        def filter(self, **wanted):
            return [log]

    monkeypatch.setattr("apps.accounts.account_purge_scrub._rows", lambda *a, **k: Rows())
    scrub_email_logs(User(pk=7), None, None)
    assert (log.to_email, log.subject, log.text_body) == ("", "", "") and saved

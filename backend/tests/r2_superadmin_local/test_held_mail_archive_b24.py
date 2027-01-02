"""backend-B24 F5 (decision 2209): archiving cancels a space's unsent mail; unarchiving sends nothing old."""
from datetime import timedelta

import pytest
from django.db.models.query import QuerySet
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.integrations.models import EmailLog
from apps.makerspaces.models import Makerspace
from apps.space_controls import held_mail

from .helpers import REASON, control, manager, space, superadmin
from .test_held_mail_release import _log


@pytest.mark.parametrize("count", [0, 2])
def test_cancel_touches_only_waiting_rows_and_audits_a_count(monkeypatch, count):
    updates, audited = [], []
    monkeypatch.setattr(QuerySet, "update", lambda rows, **values: updates.append((str(rows.query), values)) or count)
    monkeypatch.setattr(held_mail.audit, "record", lambda *args, **kwargs: audited.append((args[1], kwargs["meta"])))
    lab = Makerspace(pk=7, name="Lab", slug="lab")
    assert held_mail.cancel_held_mail(lab, None) == count
    (sql, values), = updates
    assert '"makerspace_id" = 7' in sql and "space_suspended" in sql
    assert (values["status"], values["error"]) == ("skipped", "space_archived")
    assert audited == ([("space_control.held_mail_cancelled", {"count": 2, "reason_code": "space_archived"})]
                       if count else [])


@pytest.mark.django_db
@pytest.mark.parametrize("paused", [False, True])
def test_archive_cancels_held_mail_and_unarchive_sends_nothing(monkeypatch, django_capture_on_commit_callbacks, paused):
    lab, other, root = space(), space("south-lab"), superadmin()
    manager(lab)
    if paused:
        assert control(root, lab, "suspend", {"reason": REASON}).status_code == 200
    held, deferred = _log(lab), _log(lab, error="deferred:email:2030-01-01T00:00:00+00:00")
    invite = _log(lab)
    EmailLog.objects.filter(pk=invite.pk).update(status="failed", error="space_suspended")
    foreign, uncertain = _log(other), _log(lab, email_retryable=False)
    queued = []
    monkeypatch.setattr("apps.integrations.dispatch_outbox._enqueue", queued.append)
    with django_capture_on_commit_callbacks(execute=True):
        assert control(root, lab, "archive", {}).status_code == 200
    ids = {held.pk, deferred.pk, invite.pk}
    rows = EmailLog.objects.filter(pk__in=ids).values_list("status", "error")
    assert set(rows) == {("skipped", "space_archived")}
    assert set(EmailLog.objects.filter(pk__in=[foreign.pk, uncertain.pk]).values_list("status", flat=True)) == {"pending"}
    entry = AuditLog.objects.get(makerspace=lab, action="space_control.held_mail_cancelled")
    assert entry.meta["reason_code"] == "space_archived" and entry.actor_id == root.pk
    stranded = _log(lab)
    with django_capture_on_commit_callbacks(execute=True):
        assert control(root, lab, "unarchive", {}).status_code == 200
    stranded.refresh_from_db()
    assert (stranded.status, stranded.error) == ("skipped", "space_archived")
    assert not (ids | {stranded.pk}) & set(queued)


@pytest.mark.parametrize("profile", ["free", "full"])
def test_only_a_retry_that_would_still_run_is_cancelled(monkeypatch, settings, profile):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = profile
    updates = []
    monkeypatch.setattr(QuerySet, "update", lambda rows, **values: updates.append(str(rows.query)) or 0)
    held_mail.cancel_held_mail(Makerspace(pk=7, name="Lab", slug="lab"), None)
    sql, = updates
    # The full profile has no drain: only its own task retries, and only inside the window.
    assert ('"updated_at" >=' in sql) is (profile == "full")
    assert ("% 4" in sql) is (profile == "full")
    assert "canonical_acceptance" in sql and "quota_refusal" in sql


@pytest.mark.django_db
def test_a_used_up_failure_keeps_its_record_and_a_waiting_one_its_error(settings):
    """backend-B24-r3 F6: "cancelled" is not said of mail that was tried for the last time."""
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    lab, root = space(), superadmin()
    rows = {attempts: _log(lab, source_metadata={"keep": 1}) for attempts in (0, 2, 4, 5, 8)}
    for attempts, row in rows.items():
        EmailLog.objects.filter(pk=row.pk).update(status="failed", error="smtp timeout", attempts=attempts)
    fresh = _log(lab)
    assert held_mail.cancel_held_mail(lab, root) == 4
    for attempts, row in rows.items():
        row.refresh_from_db()
        if attempts in (4, 8):
            assert (row.status, row.error, row.source_metadata) == ("failed", "smtp timeout", {"keep": 1})
        else:
            assert (row.status, row.error) == ("skipped", "space_archived")
            assert row.source_metadata == {"keep": 1, "error_before_archive": "smtp timeout"}
    fresh.refresh_from_db()
    assert (fresh.status, fresh.source_metadata) == ("skipped", {})


def test_unarchive_closes_a_stuck_send_as_unknown(monkeypatch):
    updates, audited = [], []
    monkeypatch.setattr(QuerySet, "update", lambda rows, **values: updates.append((str(rows.query), values)) or 1)
    monkeypatch.setattr(held_mail.audit, "record", lambda *args, **kwargs: audited.append(args[1]))
    assert held_mail.close_unknown_mail(Makerspace(pk=7, name="Lab", slug="lab"), None) == 1
    (sql, values), = updates
    assert '"makerspace_id" = 7' in sql and "sending" in sql and '"updated_at" <=' in sql
    assert (values["status"], values["error"], values["email_retryable"]) == ("failed", "email_result_unknown", False)
    assert audited == ["space_control.unknown_mail_closed"]


@pytest.mark.django_db
def test_retries_and_stuck_sends_do_not_go_out_after_unarchive(monkeypatch, settings, django_capture_on_commit_callbacks):
    from time import monotonic

    from apps.integrations.mail_providers import outbox

    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "free"
    lab, root = space(), superadmin()
    manager(lab)
    retry, stuck, finished, unknown = _log(lab), _log(lab), _log(lab), _log(
        lab, source_kind="notification.envelope", source_metadata={"canonical_acceptance": "unknown"})
    long_ago, soon = timezone.now() - timedelta(days=2), timezone.now() + timedelta(minutes=5)
    EmailLog.objects.filter(pk=retry.pk).update(status="failed", error="smtp", email_retry_at=soon)
    EmailLog.objects.filter(pk=stuck.pk).update(status="sending", updated_at=long_ago)
    EmailLog.objects.filter(pk=finished.pk).update(status="failed", error="refused", email_retryable=False)
    EmailLog.objects.filter(pk=unknown.pk).update(status="failed", error="timeout", updated_at=long_ago)
    with django_capture_on_commit_callbacks(execute=True):
        assert control(root, lab, "archive", {}).status_code == 200
        assert control(root, lab, "unarchive", {}).status_code == 200
    seen = {row.pk: (row.status, row.error, row.email_retryable) for row in EmailLog.objects.filter(makerspace=lab)}
    assert seen[retry.pk][:2] == ("skipped", "space_archived")
    assert seen[stuck.pk] == ("failed", "email_result_unknown", False)
    assert seen[finished.pk] == ("failed", "refused", False)
    assert seen[unknown.pk][:2] == ("failed", "timeout")
    sent = []
    monkeypatch.setattr("apps.integrations.dispatch_delivery._deliver", sent.append)
    EmailLog.objects.filter(pk=retry.pk).update(email_retry_at=None)
    outbox.drain(monotonic_deadline=monotonic() + 30)
    assert not {row.pk for row in sent} & {retry.pk, stuck.pk, finished.pk, unknown.pk}

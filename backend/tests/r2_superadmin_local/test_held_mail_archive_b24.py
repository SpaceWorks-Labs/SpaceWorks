"""backend-B24 F5 (decision 2209): archiving cancels a space's unsent mail; unarchiving sends nothing old."""
import pytest
from django.db.models.query import QuerySet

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

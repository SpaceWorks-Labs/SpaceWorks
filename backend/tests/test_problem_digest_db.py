"""The day's claim is one conditional update in PostgreSQL (persona-fx-backup F4)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.operations import problem_digest

pytestmark = pytest.mark.django_db


def test_only_one_run_a_day_claims_the_mail_and_it_is_audited(monkeypatch):
    now = timezone.now()
    monkeypatch.setattr(problem_digest, "recipients", lambda: [type("P", (), {"email": "root@example.org"})])
    monkeypatch.setattr("apps.integrations.email.email_enabled", lambda: True)
    monkeypatch.setattr(problem_digest, "_mail", lambda lines, people: len(people))
    snapshot = {"checked_at": now, "results": [
        {"key": "offsite", "status": "error", "message": "x", "makerspace_id": None}]}
    assert [problem_digest.send_problem_digest(snapshot) for _ in range(2)] == [1, 0]
    assert problem_digest.send_problem_digest({**snapshot, "checked_at": now + timedelta(days=1)}) == 1
    assert AuditLog.objects.filter(action="backup.operator_notice_sent").count() == 2

"""GAP-MEMBER2B (decision 1172): `flush_email_outbox` rerun_idempotent: the second run finds nothing left to retry."""
from io import StringIO

import pytest
from django.core.management import call_command
from django.test import override_settings

from apps.audit.models import AuditLog
from apps.integrations.models import EmailLog

pytestmark = pytest.mark.django_db


def _flush():
    out = StringIO()
    call_command("flush_email_outbox", stdout=out)
    return out.getvalue().strip()


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
def test_a_second_flush_retries_nothing_and_leaves_the_log_and_audit_as_the_first_run_made_them():
    failed = EmailLog.objects.create(to_email="gm2b-flush@example.com", subject="Retry", text_body="hello",
                                     stream="printing", event="failed", status=EmailLog.Status.FAILED, error="smtp down")
    sent = EmailLog.objects.create(to_email="gm2b-sent@example.com", subject="Sent", text_body="hello",
                                   status=EmailLog.Status.SENT)
    assert _flush() == "retried 1, skipped 0"
    failed.refresh_from_db()
    after_first = (failed.status, failed.error)
    assert failed.status in {EmailLog.Status.PENDING, EmailLog.Status.SENT}
    audits = AuditLog.objects.filter(action="email.retried").count()
    assert audits == 1
    assert _flush() == "retried 0, skipped 0"
    failed.refresh_from_db()
    sent.refresh_from_db()
    assert (failed.status, failed.error) == after_first and sent.status == EmailLog.Status.SENT
    assert AuditLog.objects.filter(action="email.retried").count() == audits

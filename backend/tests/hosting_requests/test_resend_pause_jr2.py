"""journeys-fix-r2 F6: each new applicant link ends the one before, so a double press may not kill the link just sent."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.hosting_requests import notifications, tokens, workflow
from apps.hosting_requests.exceptions import HostingRequestConflict
from apps.hosting_requests.models import HostingRequest
from tests.hosting_requests.helpers import public_row, superadmin

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("managed")]
WAITING = HostingRequest.Status.PENDING_VERIFICATION


@pytest.fixture
def sent(monkeypatch):
    links = []
    monkeypatch.setattr(notifications, "schedule_verify", lambda _row, raw: links.append(raw))
    return links


def test_a_second_resend_within_a_minute_is_refused_and_the_first_link_still_works(sent):
    actor, (row, _raw) = superadmin(), public_row(WAITING)
    workflow.resend_link(actor, row.pk)
    with pytest.raises(HostingRequestConflict) as refused:
        workflow.resend_link(actor, row.pk)
    assert (refused.value.status_code, refused.value.detail["code"]) == (409, "link_just_sent")
    row.refresh_from_db()
    assert len(sent) == 1 and row.access_token_digest == tokens.digest(sent[0])


def test_the_pause_is_over_after_a_minute_and_is_per_request(sent, monkeypatch):
    actor, (row, _raw), (other, _other_raw) = superadmin(), public_row(WAITING), public_row(WAITING, applicant_email="b@example.test")
    workflow.resend_link(actor, row.pk)
    workflow.resend_link(actor, other.pk)
    later = timezone.now() + timedelta(seconds=61)
    monkeypatch.setattr(timezone, "now", lambda: later)
    workflow.resend_link(actor, row.pk)
    assert len(sent) == 3
    assert AuditLog.objects.filter(action="hosting_request.link_resent", target_id=str(row.pk)).count() == 2


def test_after_a_failed_mail_the_next_press_sends_again(sent):
    """r3 F2: the pause protects a link that went out. The mail of the second press is on its way, so a third waits."""
    from apps.integrations.models_email import EmailLog

    actor, (row, _raw) = superadmin(), public_row(WAITING)
    workflow.resend_link(actor, row.pk)
    EmailLog.objects.create(source_kind=notifications.SOURCE_KIND, source_id=row.pk, event="hosting_request_verify",
                            stream="governance", audience="applicant", connection_kind="platform",
                            status=EmailLog.Status.FAILED, email_retryable=False)
    workflow.resend_link(actor, row.pk)
    assert len(sent) == 2
    with pytest.raises(HostingRequestConflict):
        workflow.resend_link(actor, row.pk)


def test_the_detail_says_how_the_newest_link_mail_went(monkeypatch):
    from apps.space_controls.views_onboarding import HostingRequestDetailSerializer

    row, _raw = public_row(WAITING)
    assert HostingRequestDetailSerializer(row).data["latest_link_delivery"] is None
    monkeypatch.setattr(notifications, "dispatch_email", lambda **_kwargs: 1 / 0)
    notifications._send(row.pk, to_email="ada@example.test", subject="s", text_body="b",
                        event="hosting_request_verify", audience="applicant")
    assert HostingRequestDetailSerializer(row).data["latest_link_delivery"] == "failed"

"""D15 notice proof for `hosting_request_created`.

The real writer is `provision.approve_and_create`: once the space, owner organization and both invitations exist, it
queues one platform mail to the applicant ("your workspace is ready"). The row written is the applicant-keyed
`EmailLog` (source `hosting_request`, no makerspace, no stored body) plus the message in the locmem outbox.
"""
import pytest
from django.core import mail
from rest_framework.exceptions import PermissionDenied

from apps.accounts.models import User
from apps.hosting_requests import provision
from apps.hosting_requests.exceptions import HostingRequestConflict
from apps.integrations.models import EmailLog
from tests.hosting_requests.helpers import public_row, superadmin

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications, pytest.mark.usefixtures("managed")]


def _ready_mail():
    return [message for message in mail.outbox if "workspace is ready" in message.subject]


def test_hosting_request_created_mails_only_the_applicant_once_and_a_refused_or_repeated_approval_adds_none(
        django_capture_on_commit_callbacks):
    key = "hosting_request_created"
    root = superadmin("d15-hosting-root")
    plain = User.objects.create_user(username="d15-hosting-plain", email="plain@example.test")
    row, _ = public_row(applicant_email="applicant@example.test", space_name="D15 Space", proposed_slug="d15-space",
                        new_organization_name="D15 Space Org")
    logs = EmailLog.objects.filter(event=key)
    with django_capture_on_commit_callbacks(execute=True):
        with pytest.raises(PermissionDenied):  # only a platform superadmin may approve
            provision.approve_and_create(plain, row.pk)
    assert logs.count() == 0 and _ready_mail() == []
    with django_capture_on_commit_callbacks(execute=True):
        approved, space = provision.approve_and_create(root, row.pk)
    assert approved.created_makerspace_id == space.pk
    assert logs.count() == 1
    log = logs.get()
    assert (log.source_kind, log.source_id, log.audience, log.connection_kind) == (
        "hosting_request", row.pk, "applicant", "platform")
    assert log.makerspace_id is None
    assert log.text_body == ""  # the body is never stored
    ready = _ready_mail()
    assert len(ready) == 1
    assert ready[0].to == ["applicant@example.test"]  # the applicant only: not the superadmin, not the space
    assert not EmailLog.objects.filter(event="hosting_request_accepted").exists()  # the accept mail is suppressed here
    with django_capture_on_commit_callbacks(execute=True):
        with pytest.raises(HostingRequestConflict):  # a space already exists for this request
            provision.approve_and_create(root, row.pk)
    assert logs.count() == 1 and len(_ready_mail()) == 1

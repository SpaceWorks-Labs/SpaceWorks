"""The mail with a report's link keeps the file for as long as the link lasts. That is a write of the space: where the
space takes no writes, no link is made, nothing leaves, and the mail goes out when the space is open again."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.integrations.dispatch import _deliver
from apps.integrations.models_email import EmailLog
from apps.makerspaces.models import Makerspace
from apps.notifications.push_space import REFUSED
from apps.operations import report_delivery_mail as mail
from apps.operations import report_schedule_services as services
from apps.operations.models import ReportDelivery
from tests.closed_space_helpers import CLOSED, close
from tests.operations.test_report_delivery_waiting_b21 import world  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("how", CLOSED)
def test_a_space_that_closes_before_the_link_sends_nothing_until_it_is_open(world, monkeypatch, how):  # noqa: F811
    from django.core import mail as outbox
    space, schedule = world
    monkeypatch.setattr("apps.integrations.timing_dispatch.quiet_until", lambda *_a: timezone.now() + timedelta(hours=9))
    delivery = services.run_schedule(schedule.pk, force=True)
    monkeypatch.setattr("apps.integrations.timing_dispatch.quiet_until", lambda *_a: None)
    soon = timezone.now() + timedelta(minutes=1)
    ReportDelivery.objects.filter(pk=delivery.pk).update(expires_at=soon)
    log = EmailLog.objects.get(source_kind=mail.SOURCE, source_id=delivery.pk)

    keep = mail._keep_file_until

    def shut_then_keep(*args):
        close(space, how)  # after every other check, so only this write can still notice
        keep(*args)

    with monkeypatch.context() as patch:
        patch.setattr(mail, "_keep_file_until", shut_then_keep)
        patch.setattr("apps.operations.report_delivery_storage.signed_download_url", lambda *_a: pytest.fail("made a link"))
        with pytest.raises(REFUSED):
            _deliver(log)
    delivery.refresh_from_db()
    log.refresh_from_db()
    assert (outbox.outbox, log.status, log.attempts, delivery.expires_at) == ([], "pending", 0, soon)

    Makerspace.objects.filter(pk=space.pk).update(archived_at=None, lifecycle_state="active")
    _deliver(EmailLog.objects.get(pk=log.pk))
    delivery.refresh_from_db()
    assert len(outbox.outbox) == 1 and delivery.status == "sent" and delivery.expires_at > soon

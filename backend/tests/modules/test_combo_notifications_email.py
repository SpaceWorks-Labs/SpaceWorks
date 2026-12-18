"""The notification inbox and tenant email have independent switches."""

import pytest
from django.urls import reverse

from apps.integrations.models import EmailLog
from apps.notifications.emit import emit_notification
from apps.notifications.models import Notification
from tests.modules.family_helpers import account, client, family_space
from tests.modules.test_offstate_notifications import email_dispatch

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("notifications_on", [False, True])
@pytest.mark.parametrize("email_on", [False, True])
def test_inbox_and_ordinary_email_follow_only_their_own_switches(
    notifications_on, email_on, mailoutbox, django_capture_on_commit_callbacks,
):
    modules = [key for key, enabled in (("notifications", notifications_on), ("email", email_on)) if enabled]
    space = family_space("mm2-inbox-mail", *modules, loans=True)
    staff = client(account("mm2-inbox-mail-admin", staff=True))

    with django_capture_on_commit_callbacks(execute=True):
        emit_notification(space, title="Loan received", event="request.submitted")
    response = staff.get(reverse("notifications:notifications-list", args=[space.pk]))
    rows = Notification.objects.filter(makerspace=space, event="request.submitted")
    if notifications_on:
        assert response.status_code == 200, response.data
        assert [row["title"] for row in response.data["results"]] == ["Loan received"]
        assert rows.count() == 1
    else:
        assert (response.status_code, response.data["code"], response.data["module"]) == (
            404, "module_disabled", "notifications",
        )
        assert not rows.exists()

    sent = email_dispatch(space)
    if email_on:
        assert sent.status == EmailLog.Status.SENT
        assert [message.to for message in mailoutbox] == [["recipient@example.test"]]
    else:
        assert sent.status == EmailLog.Status.SKIPPED
        assert mailoutbox == []

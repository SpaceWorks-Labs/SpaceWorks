"""FIX-923: lease_save bypasses post_save, so it replays the EmailLog failure notice for the lease winner only."""
from unittest.mock import patch

import pytest

from apps.integrations.delivery_lease import LeaseLost, lease_save, new_token
from apps.integrations.models import EmailLog
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db


def _log(space):
    return EmailLog.objects.create(to_email="m@example.com", subject="s", text_body="b", makerspace=space,
                                   status="sending", lease_token=new_token())


def test_failure_transition_notifies_once_for_the_lease_holder():
    log = _log(make_space("fix923-lease"))
    log.status, log.attempts = "failed", 1
    with patch("apps.operations.notifications_p2_alerts.notify_email_failure") as notify:
        lease_save(log, ["status", "attempts", "updated_at"])
    assert notify.call_count == 1


def test_lost_lease_never_notifies():
    log = _log(make_space("fix923-lost"))
    EmailLog.objects.filter(pk=log.pk).update(lease_token=new_token())
    log.status, log.attempts = "failed", 1
    with patch("apps.operations.notifications_p2_alerts.notify_email_failure") as notify:
        with pytest.raises(LeaseLost):
            lease_save(log, ["status", "attempts", "updated_at"])
    notify.assert_not_called()


def test_non_failure_transition_does_not_notify():
    log = _log(make_space("fix923-sent"))
    log.status, log.attempts = "sent", 1
    with patch("apps.operations.notifications_p2_alerts.notify_email_failure") as notify:
        lease_save(log, ["status", "attempts", "updated_at"])
    notify.assert_not_called()

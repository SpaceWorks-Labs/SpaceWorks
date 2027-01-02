"""Timing inputs are bounded; a queue digest never opts a person into email."""
import pytest
from rest_framework.exceptions import ValidationError

from apps.integrations.notification_money_timing import validate, offsets, digest
from apps.integrations.models_timing import NotificationTimingPolicy
from apps.notifications.models_preferences import NotificationPreference
from tests.accounts.account_factories import make_staff
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("value", [
    {"account.access_restricted": {"digest": True}}, {"platform.hosting_invoice_due_soon": {"offsets": [-86400]}},
    {"reimbursement.claim_reminder": {"offsets": [-3599]}}, {"reimbursement.claim_reminder": {"offsets": [86400]}},
    {"reimbursement.claim_reminder": {"offsets": [True]}}, {"reimbursement.claim_reminder": {"offsets": [{}]}},
    {"reimbursement.claim_reminder": {"offsets": [-3600] * 2}},
    {"event_payout.details_reminder": {"offsets": [2592001]}},
    {"reimbursement.queue": {"digest": "yes"}}, {"reimbursement.queue": {"offsets": []}},
])
def test_hostile_offsets_and_security_or_hosting_timing_are_refused(value):
    with pytest.raises(ValidationError) as error:
        validate(value)
    assert error.value.status_code == 400
    assert error.value.get_codes() == ["invalid"]


def test_configured_offsets_and_email_only_queue_digest_keep_feature_gates():
    space = make_space("money-queue-timing")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"notifications"})
    space.enabled_features = sorted(set(space.enabled_features) | {"notifications.digests"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    user = make_staff(space, username="queue-timing-manager")
    policy = NotificationTimingPolicy.objects.create(makerspace=space, event_options=validate({
        "reimbursement.claim_reminder": {"offsets": [-3600, -2592000]}, "reimbursement.claim_submitted": {"digest": True}}))
    assert offsets(space, "reimbursement.claim_reminder") == (-3600, -2592000)
    assert digest(space, user, "events", "reimbursement.claim_submitted", "event.reimbursement.queue") is False
    saved = NotificationPreference.objects.create(makerspace=space, user=user, category="events", channels=["email"])
    assert digest(space, user, "events", "reimbursement.claim_submitted", "event.reimbursement.queue") is True
    saved.channels = ["email", "in_app"]
    saved.save(update_fields=["channels"])
    assert digest(space, user, "events", "reimbursement.claim_submitted", "event.reimbursement.queue") is False
    saved.channels = ["email"]
    saved.save(update_fields=["channels"])
    space.enabled_features.remove("notifications.digests")
    space.save(update_fields=["enabled_features"])
    assert digest(space, user, "events", "reimbursement.claim_submitted", "event.reimbursement.queue") is False
    assert NotificationTimingPolicy.objects.get(pk=policy.pk).event_options["reimbursement.claim_submitted"] == {"digest": True}

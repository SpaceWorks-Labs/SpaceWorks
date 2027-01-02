"""D13 targeted edges: gate links whose reading app owns no switch and had no proving test elsewhere.

Each case drives the real reader in both switch states of its upstream and back, with exact rows.
"""
import pytest
from django.db import transaction

from apps.accounts.models import User
from apps.managed_hosting import limit_notices
from apps.notifications.models_inbox import NotificationInboxRow
from apps.payments.event_payouts import notices as payout_notices
from tests.census.switches_census_D13 import CORE, flip_module, world
from tests.payments.event_payouts.conftest import finance_bundle  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.area_platform, pytest.mark.area_notifications,
              pytest.mark.area_payments_ledger]


def _root(name):
    return User.objects.create_superuser(username=name, email=f"{name}@example.test", display_name=name,
                                         role=User.Role.SUPERADMIN, access_status=User.AccessStatus.ACTIVE)


def test_platform_limit_notice_follows_the_notifications_module_both_ways():
    space = world("d13e-limit-notice", {"notifications"})
    root = _root("d13e-limit-root")
    recipients = sorted([root.pk, User.objects.get(username="d13-settings-root").pk])
    rows = NotificationInboxRow.objects.filter(makerspace=space, event=limit_notices.EVENT)
    assert sorted(user.pk for user in limit_notices.recipients(space)) == recipients

    flip_module(space, "notifications", on=False)
    limit_notices.notify_reached(space, "sms_messages", "2026-11", "SMS messages")
    assert rows.count() == 0, "a switched-off inbox must never receive the platform-limit notice"

    flip_module(space, "notifications", on=True)
    limit_notices.notify_reached(space, "sms_messages", "2026-11", "SMS messages")
    limit_notices.notify_reached(space, "sms_messages", "2026-11", "SMS messages")
    assert list(rows.order_by("user_id").values_list("user_id", "feature")) == [
        (user_id, "api_access") for user_id in recipients]

    # Downstream direction: notifications switched off again keeps the delivered notice (data kept).
    flip_module(space, "notifications", on=False)
    assert rows.count() == 2


@pytest.mark.django_db(transaction=True)
def test_event_payout_notice_email_is_independent_but_inbox_needs_both_gates(finance_bundle, settings):
    """Decisions 602/605, G04: core finance intents survive removal of the inbox."""
    from django.utils import timezone
    from apps.integrations.models import NotificationPreference
    from apps.integrations.models_contract import NotificationEnvelope
    from apps.integrations.notification_resolution import resolve
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    _root("d13-settings-root")
    space, owner = finance_bundle.space, finance_bundle.owner
    owner.email_verified_at = timezone.now()
    owner.save(update_fields=["email_verified_at"])
    space.enabled_modules = sorted(CORE | set(space.enabled_modules) | {"email", "notifications"})
    space.enabled_features = sorted(set(space.enabled_features) | {"notifications.member_inbox"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    NotificationPreference.objects.update_or_create(makerspace=space, feature="payments", channel="email",
        defaults={"enabled": True})
    with transaction.atomic():
        envelope = payout_notices.enqueue_locked(finance_bundle.obligation, "approved")
    assert (envelope.recipient_id, envelope.event, envelope.source_kind) == (
        owner.pk, "event_payout.approved", "finance.event_payout")
    assert [target.channel for target in resolve(envelope)] == ["email", "in_app"]
    flip_module(space, "notifications", on=False)
    with transaction.atomic():
        assert payout_notices.enqueue_locked(finance_bundle.obligation, "approved").pk == envelope.pk
    assert [target.channel for target in resolve(envelope)] == ["email"]
    flip_module(space, "notifications", on=True)
    space.enabled_features = [key for key in space.enabled_features if key != "notifications.member_inbox"]
    space.save(update_fields=["enabled_features"])
    assert [target.channel for target in resolve(envelope)] == ["email"]
    space.enabled_features.append("notifications.member_inbox")
    space.save(update_fields=["enabled_features"])
    assert [target.channel for target in resolve(envelope)] == ["email", "in_app"]
    assert NotificationEnvelope.objects.filter(source_kind="finance.event_payout", source_id=str(finance_bundle.obligation.pk)).count() == 1

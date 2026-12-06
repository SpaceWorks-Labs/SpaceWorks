import pytest
from django.db import transaction
from django.utils import timezone
from apps.integrations.models import NotificationPreference
from apps.integrations.notification_catalog import FEATURE_EVENTS
from apps.integrations.notification_catalog_money import PAYOUT_EVENTS, template_key
from apps.integrations.email_templates_registry import get_entry
from apps.integrations.notification_resolution import resolve
from apps.payments.event_payouts.notices import enqueue_locked
from tests.payments.event_payouts.conftest import finance_bundle  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


def test_core_payout_private_email_independent_of_events_inbox_and_rail(finance_bundle, settings):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    b = finance_bundle
    b.owner.email_verified_at = timezone.now()
    b.owner.save(update_fields=["email_verified_at"])
    b.space.enabled_modules = ["email", "staff_admin"]
    b.space.save(update_fields=["enabled_modules"])
    NotificationPreference.objects.create(makerspace=b.space, feature="payments", channel="email", enabled=True)
    with transaction.atomic():
        one = enqueue_locked(b.obligation, "approved")
        two = enqueue_locked(b.obligation, "approved")
    assert one.pk == two.pk
    assert one.recipient_id == b.owner.pk
    assert [target.channel for target in resolve(one)] == ["email"]
    assert one.deliveries.filter(channel="in_app").count() == 0
    NotificationPreference.objects.filter(makerspace=b.space, feature="payments", channel="email").update(enabled=False)
    assert resolve(one) == []
    NotificationPreference.objects.filter(makerspace=b.space, feature="payments", channel="email").update(enabled=True)
    from apps.notifications.models_preferences import NotificationPreference as PersonalPreference
    PersonalPreference.objects.create(makerspace=b.space, user=b.owner, category="payments", channels=[], email_fallback=False)
    assert resolve(one) == []


def test_all_payout_keys_have_editable_private_navigation_templates():
    from apps.payments.event_payouts.notices import KINDS
    from apps.integrations.notification_catalog_money import PAYOUT_KINDS
    assert set(KINDS) == set(PAYOUT_KINDS)
    for event in PAYOUT_EVENTS:
        assert event in FEATURE_EVENTS["payments"]
        audience = "staff" if event == "event_payout.payee_review_required" else "requester"
        entry = get_entry("payments", audience, template_key(event))
        assert entry is not None
        assert {field["name"] for field in entry.fields} == {"makerspace.name"}

"""REVIEW-845: one live provider session per hosting invoice, so a payer cannot pay twice."""
from unittest.mock import Mock

import pytest
import stripe
from django.utils import timezone

from apps.managed_hosting import online
from apps.managed_hosting.models import HostingInvoice, PlatformHostingBillingSettings
from apps.space_controls.errors import SpaceControlConflict
from tests.return_helpers import make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_platform]


def sdk_session(values):
    """A real SDK object: it has no dict methods."""
    return stripe.checkout.Session.construct_from(values, "sk_test_unused")


@pytest.fixture
def world(settings, monkeypatch):
    settings.MANAGED_PLANS_ENABLED, settings.MANAGED_BILLING_ONLINE_ENABLED = True, True
    settings.PUBLIC_APP_BASE_URL = "https://space.invalid"
    cfg = PlatformHostingBillingSettings.load()
    cfg.provider = "stripe"
    cfg.set_secret("stripe_secret_key", "sk_845")
    cfg.set_secret("stripe_webhook_secret", "whsec_test")
    cfg.save()
    space = make_space("checkout-845")
    invoice = HostingInvoice.objects.create(
        number="R845-1", makerspace=space, makerspace_id_snapshot=space.pk, makerspace_name=space.name,
        description="Hosting", amount_minor=100, currency="INR", due_on=timezone.localdate())
    create = Mock(return_value={"id": "cs_1", "url": "https://pay.invalid/1"})
    retrieve = Mock(return_value=sdk_session({"status": "open", "url": "https://pay.invalid/1"}))
    monkeypatch.setattr(stripe.checkout.Session, "create", create)
    monkeypatch.setattr(stripe.checkout.Session, "retrieve", retrieve)
    return space, invoice, create, retrieve


def test_second_checkout_returns_the_live_session(world):
    space, invoice, create, retrieve = world
    assert online.start_checkout(space.pk, invoice.pk) == "https://pay.invalid/1"
    assert online.start_checkout(space.pk, invoice.pk) == "https://pay.invalid/1"
    assert create.call_count == 1 and retrieve.call_count == 1


def test_expired_session_is_replaced(world):
    space, invoice, create, retrieve = world
    online.start_checkout(space.pk, invoice.pk)
    retrieve.return_value = sdk_session({"status": "expired", "url": None})
    create.return_value = {"id": "cs_2", "url": "https://pay.invalid/2"}
    assert online.start_checkout(space.pk, invoice.pk) == "https://pay.invalid/2"
    assert HostingInvoice.objects.get(pk=invoice.pk).provider_session_id == "cs_2"


def test_completed_unsettled_session_blocks_a_second(world):
    space, invoice, create, retrieve = world
    online.start_checkout(space.pk, invoice.pk)
    retrieve.return_value = sdk_session({"status": "complete", "url": None})
    with pytest.raises(SpaceControlConflict) as caught:
        online.start_checkout(space.pk, invoice.pk)
    assert caught.value.detail["code"] == "checkout_completing" and create.call_count == 1


def test_fresh_pending_marker_refuses_a_concurrent_starter(world):
    space, invoice, create, _ = world
    HostingInvoice.objects.filter(pk=invoice.pk).update(provider_session_id=f"{online.PENDING}{__import__('time').time()}")
    with pytest.raises(SpaceControlConflict) as caught:
        online.start_checkout(space.pk, invoice.pk)
    assert caught.value.detail["code"] == "checkout_in_progress" and create.call_count == 0


def test_provider_failure_releases_the_marker(world):
    space, invoice, create, _ = world
    create.side_effect = RuntimeError("boom")
    with pytest.raises(online.ProviderUnavailable):
        online.start_checkout(space.pk, invoice.pk)
    assert HostingInvoice.objects.get(pk=invoice.pk).provider_session_id == ""


def test_session_for_a_different_amount_is_not_reused(world):
    space, invoice, create, retrieve = world
    online.start_checkout(space.pk, invoice.pk)
    retrieve.return_value = sdk_session({"status": "open", "url": "https://pay.invalid/1", "amount_total": 999, "currency": "inr"})
    create.return_value = {"id": "cs_3", "url": "https://pay.invalid/3"}
    assert online.start_checkout(space.pk, invoice.pk) == "https://pay.invalid/3"

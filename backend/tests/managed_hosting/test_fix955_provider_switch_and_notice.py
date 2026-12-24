"""FIX-955 (REVIEW-DEEPUX 7, 8): a provider switch closes the old live session; the mismatch notice's admin
lookup runs inside its savepoint."""
from unittest.mock import Mock

import pytest
import stripe
from django.db import connection
from django.utils import timezone

from apps.accounts.models import User
from apps.managed_hosting import mismatch_notice, online
from apps.managed_hosting.models import HostingInvoice, PlatformHostingBillingSettings
from tests.return_helpers import make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_platform]


def sdk_session(values):
    """A real SDK object: it has no dict methods."""
    return stripe.checkout.Session.construct_from(values, "sk_test_unused")


def _invoice(slug, **extra):
    space = make_space(slug)
    return space, HostingInvoice.objects.create(
        number=f"F955-{slug}", makerspace=space, makerspace_id_snapshot=space.pk, makerspace_name=space.name,
        description="Hosting", amount_minor=100, currency="INR", due_on=timezone.localdate(), **extra)


def test_switching_provider_closes_the_other_providers_live_session(settings, monkeypatch):
    settings.MANAGED_PLANS_ENABLED, settings.MANAGED_BILLING_ONLINE_ENABLED = True, True
    settings.PUBLIC_APP_BASE_URL = "https://space.invalid"
    cfg = PlatformHostingBillingSettings.load()
    cfg.provider, cfg.razorpay_key_id = "razorpay", "rzp_955"
    cfg.set_secret("razorpay_key_secret", "secret")
    cfg.set_secret("razorpay_webhook_secret", "whsec_test")
    cfg.set_secret("stripe_secret_key", "sk_955")
    cfg.set_secret("stripe_webhook_secret", "whsec_test")
    cfg.save()
    space, invoice = _invoice("switch-955", provider="stripe", provider_session_id="cs_old")
    expire = Mock(return_value={})
    monkeypatch.setattr(stripe.checkout.Session, "expire", expire)
    monkeypatch.setattr(stripe.checkout.Session, "retrieve", Mock(return_value=sdk_session({"status": "open"})))  # REVIEW-960 F10 check
    post = Mock(return_value=Mock(json=lambda: {"id": "plink_new", "short_url": "https://r.invalid/new"}))
    monkeypatch.setattr(online.requests, "post", post)
    assert online.start_checkout(space.pk, invoice.pk) == "https://r.invalid/new"
    assert expire.call_count == 1 and expire.call_args.args == ("cs_old",)  # closed with ITS own provider
    invoice.refresh_from_db()
    assert (invoice.provider, invoice.provider_session_id) == ("razorpay", "plink_new")


def test_a_live_pending_marker_is_never_closed_as_a_session(settings):
    space, invoice = _invoice("marker-955", provider="stripe", provider_session_id="cs_open")
    _inv, handle, marker, stale = online._claim(space.pk, invoice.pk, "stripe")
    assert (handle, marker, stale) == ("cs_open", None, None)  # same provider: reused, nothing superseded
    _inv, handle, marker, stale = online._claim(space.pk, invoice.pk, "razorpay")
    assert handle is None and marker.startswith(online.PENDING) and stale == ("stripe", "cs_open")


def test_admin_lookup_failure_is_contained_by_the_savepoint(monkeypatch):
    """A DB error in the superadmin query must not leave the CALLER's transaction aborted."""
    _space, invoice = _invoice("notice-955")
    real = User.objects.filter

    def broken(*args, **kwargs):
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM no_such_table_955")  # a real DB error: aborts the open transaction
        return real(*args, **kwargs)

    monkeypatch.setattr(User.objects, "filter", broken)
    mismatch_notice.notify_superadmins(invoice, "pay_955")
    monkeypatch.undo()
    assert HostingInvoice.objects.filter(pk=invoice.pk).exists()  # the outer transaction is still usable

"""Gift campaign deadlines, currency precision and replay without an online rail."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from apps.audit.models import AuditLog
from apps.makerspaces.guards import SurfaceOff
from apps.payments.donations.gates import DonationRefused
from apps.payments.donations.models import Donation, DonationCampaign, DonationPledge
from apps.payments.donations.services import clean_amount, create_gift, open_campaign
from apps.payments.models import Payment
from tests.payments.test_audit_0120_seams_events_shop_membership_donations import _donor, _gift_space
from tests.payments.switch_helpers_cx11b_p2 import no_policy_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_payments_ledger]


@pytest.mark.parametrize("raw", [None, True, {}, [], "", "<script>x</script>", "Infinity"])
def test_malformed_amount_is_typed_and_cannot_create_money(raw):
    space = _gift_space("wp5-gift-input")
    before = Payment.objects.count(), Donation.objects.count(), AuditLog.objects.count()
    with no_policy_writes(), pytest.raises(DonationRefused) as refused:
        clean_amount(space, raw)
    assert (refused.value.status_code, refused.value.detail["code"]) == (400, "amount_invalid")
    assert (Payment.objects.count(), Donation.objects.count(), AuditLog.objects.count()) == before


@pytest.mark.parametrize("currency,raw", [("usd", "9.999"), ("jpy", "1.001"), ("kwd", "1.234")])
def test_uncapturable_gift_amount_is_exact_refusal_without_rows(currency, raw):
    space = _gift_space("wp5-gift-grid", currency)
    before = Payment.objects.count(), Donation.objects.count(), AuditLog.objects.count()
    with no_policy_writes(), pytest.raises(DonationRefused) as refused:
        clean_amount(space, raw)
    assert (refused.value.status_code, refused.value.detail["code"]) == (400, "amount_invalid")
    assert refused.value.detail["field"] == "amount"
    assert (Payment.objects.count(), Donation.objects.count(), AuditLog.objects.count()) == before


@pytest.mark.parametrize("offset,admitted", [(-1, False), (0, False), (1, True)])
def test_campaign_end_boundary_is_exclusive_and_same_in_dst_space(offset, admitted, monkeypatch):
    space = _gift_space("wp5-campaign-clock")
    space.timezone = "America/New_York"
    space.save(update_fields=["timezone"])
    now = datetime(2026, 11, 1, 6, 0, tzinfo=timezone.utc)
    campaign = DonationCampaign.objects.create(makerspace=space, name="تبرعات 🔧", slug="wp5-fund", currency="usd",
        is_active=True, is_public=True, starts_at=now - timedelta(days=1), ends_at=now + timedelta(microseconds=offset))
    monkeypatch.setattr("apps.payments.donations.services.timezone.now", lambda: now)
    with no_policy_writes():
        if admitted:
            assert open_campaign(space, campaign.pk).pk == campaign.pk
        else:
            with pytest.raises(DonationRefused) as refused:
                open_campaign(space, campaign.pk)
            assert (refused.value.status_code, refused.value.detail["code"]) == (400, "campaign_closed")
    assert Donation.objects.count() == Payment.objects.count() == 0


def test_unicode_gift_replay_keeps_exactly_one_ledger_charge_and_audit():
    space = _gift_space("wp5-gift-replay")
    donor = _donor(space, "wp5-donor")
    first, payment = create_gift(space, donor, amount=Decimal("9.99"), note="تبرع 🔧 <script>x</script>")
    before = list(AuditLog.objects.order_by("pk").values())
    second, again = create_gift(space, donor, amount=Decimal("9.99"), note="تبرع 🔧 <script>x</script>")
    assert (first.pk, payment.pk) == (second.pk, again.pk)
    assert (payment.amount, payment.currency, payment.provider) == (Decimal("9.99"), "usd", "unclaimed")
    assert first.donor_note == "تبرع 🔧 <script>x</script>"
    assert Donation.objects.filter(makerspace=space).count() == Payment.objects.filter(makerspace=space).count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="donation.created").count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="payment.created").count() == 1
    assert list(AuditLog.objects.order_by("pk").values()) == before


@pytest.mark.parametrize("key", ["finance.donations", "finance.recurring_donations", "charges.enabled", "charges.donations"])
def test_pledge_worker_switch_refuses_without_advancing_then_restores_only_current_period(key):
    from datetime import date
    from apps.payments.donations.pledges import raise_period
    from tests.payments.route_support_cx11b_g5 import no_domain_writes
    space = _gift_space("wp5-pledge-restoration")
    space.enabled_features = sorted(set(space.enabled_features) | {"finance.recurring_donations"})
    space.save(update_fields=["enabled_features"])
    donor = _donor(space, "wp5-pledge-restoration-donor")
    pledge = DonationPledge.objects.create(makerspace=space, donor=donor.account, donor_name=donor.name,
        amount="9.99", currency="usd", starts_on=date(2026, 1, 1), next_due_on=date(2026, 1, 1),
        interval="monthly", created_by=donor.actor)
    original = list(space.enabled_features)
    space.enabled_features = [feature for feature in original if feature != key]
    space.save(update_fields=["enabled_features"])
    before = (list(DonationPledge.objects.order_by("pk").values()), list(Payment.objects.order_by("pk").values()),
              list(Donation.objects.order_by("pk").values()), list(AuditLog.objects.order_by("pk").values()))
    with no_domain_writes(), pytest.raises(DonationRefused if key.startswith("charges.") else SurfaceOff) as refused:
        raise_period(pledge, date(2026, 4, 15))
    expected = (400, "charges_off") if key.startswith("charges.") else (404, "feature_disabled")
    assert (refused.value.status_code, str(refused.value.detail["code"])) == expected
    assert (list(DonationPledge.objects.order_by("pk").values()), list(Payment.objects.order_by("pk").values()),
            list(Donation.objects.order_by("pk").values()), list(AuditLog.objects.order_by("pk").values())) == before
    space.enabled_features = original
    space.save(update_fields=["enabled_features"])
    gift = raise_period(pledge, date(2026, 4, 15))
    payment = Payment.objects.get(subject_type="donation", subject_id=gift.pk)
    assert (gift.period_start, gift.source, payment.amount, payment.currency, payment.provider) == (
        date(2026, 4, 1), "pledge", Decimal("9.99"), "usd", "unclaimed")
    assert Donation.objects.filter(pledge=pledge).count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="pledge.period_raised").count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="payment.created").count() == 1
    pledge.refresh_from_db()
    assert pledge.next_due_on == date(2026, 5, 1)
    after = list(AuditLog.objects.order_by("pk").values())
    with no_domain_writes():
        assert raise_period(pledge, date(2026, 4, 15)) is None
    assert list(AuditLog.objects.order_by("pk").values()) == after

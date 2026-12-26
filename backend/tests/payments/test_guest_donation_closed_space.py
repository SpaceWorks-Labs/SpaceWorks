"""Through the route: what a guest's donation link shows after the space closed (decision 2327)."""
import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.makerspaces.models import Makerspace
from apps.payments.donations.identity import PLEDGE_SALT, STATUS_SALT, link_token
from apps.payments.donations.models import Donation, DonationPledge
from apps.payments.models import Payment
from tests.payments.ledger_fixtures_cx11b_g5 import seed

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("closed", [{"archived_at": timezone.now()}, {"lifecycle_state": "suspended"}])
def test_only_the_paid_gift_stays_readable(closed):
    s = seed(False)

    def gift(status):
        paid = status == "paid"
        row = Donation.objects.create(makerspace=s.space, donor_name="Giver", donor_email="giver@example.test",
                                      amount="10.00", currency="inr", created_by=s.actor, status=status,
                                      paid_at=timezone.now() if paid else None)
        Payment.objects.create(makerspace=s.space, subject_type="donation", subject_id=row.pk, amount="10.00",
                               currency="inr", created_by=s.actor, provider="unclaimed",
                               status=Payment.Status.PAID_ONLINE if paid else Payment.Status.PENDING)
        return reverse("public-donation-status", kwargs={"token": link_token(row, "access_secret", STATUS_SALT)})

    pledge = DonationPledge.objects.create(
        makerspace=s.space, donor_name="Giver", amount="10.00", currency="inr", starts_on=timezone.localdate(),
        next_due_on=timezone.localdate(), created_by=s.actor)
    refused = [gift("pending"), reverse("public-pledge-manage", kwargs={
        "token": link_token(pledge, "manage_secret", PLEDGE_SALT)})]
    paid, client = gift("paid"), APIClient()
    assert [client.get(url).status_code for url in (*refused, paid)] == [200, 200, 200]
    Makerspace.objects.filter(pk=s.space.pk).update(**closed)
    assert [client.get(url).json()["code"] for url in refused] == ["donation_link_invalid"] * 2
    answer = client.get(paid)
    assert answer.status_code == 200 and answer.json()["offline"] is None and not answer.json()["online_available"]

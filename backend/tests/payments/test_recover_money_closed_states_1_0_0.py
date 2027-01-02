"""RECOVER-MONEY (decision 1217): the CLOSED half of the state cells, with exact statuses and codes.

"Closed" is the object's terminal or retired condition (a cancelled pledge, an archived sponsor, an expired pay link,
an order already ready/collected/cancelled). Every call is followed by a re-read: a refusal is only a proof when the
row it refused is exactly as it was and no audit row was written.
"""
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.payments.models import DonationPledge, PaymentClaim, PaymentPayLink, Sponsor
from tests.l18_local.helpers import client, setup
from tests.l18_local.test_flow_money_states_1_0_0 import _sponsor, _url
from tests.l18_local.test_pledges import _pledge

pytestmark = pytest.mark.django_db


def _code(response):
    body = response.json() if response.content else {}
    return response.status_code, body.get("code") if isinstance(body, dict) else None


def _frozen(row):
    return type(row).objects.filter(pk=row.pk).values().get()


def test_a_cancelled_pledge_is_final_on_the_staff_and_the_guest_route():
    from apps.payments.donations.identity import PLEDGE_SALT, link_token

    space, manager, donor = setup("rcm-pledge", "finance.recurring_donations")
    pledge = _pledge(space, donor)
    staff_url = f"/api/v1/admin/makerspace/{space.pk}/donations/pledges/{pledge.pk}"
    assert client(manager).post(staff_url, {"action": "cancel"}, format="json").status_code == 200
    cancelled = _frozen(pledge)
    assert cancelled["status"] == DonationPledge.Status.CANCELLED
    audits = AuditLog.objects.count()
    seen = {action: _code(client(manager).post(staff_url, {"action": action}, format="json"))
            for action in ("resume", "pause", "cancel")}
    token = link_token(pledge, "manage_secret", PLEDGE_SALT)
    guest = {action: _code(APIClient().post(f"/api/v1/public/pledge-links/{token}", {"action": action}, format="json"))
             for action in ("resume", "pause", "cancel")}
    assert seen == {a: (400, "pledge_cancelled") for a in seen}, seen
    # the guest link of a cancelled pledge is dead: the same answer as a link that never existed
    assert guest == {a: (404, "donation_link_invalid") for a in guest}, guest
    assert _frozen(pledge) == cancelled and AuditLog.objects.count() == audits


def test_an_archived_sponsor_stays_editable_but_stays_archived_and_takes_no_charge():
    """Decision (RECOVER-MONEY): archiving retires the sponsor from the wall and from NEW money; the profile remains
    editable (a contact or blurb correction is not money) and the edit never un-archives it."""
    space, manager, _donor = setup("rcm-spon", "finance.sponsors")
    sponsor = _sponsor(space, manager)
    base = f"/api/v1/admin/makerspace/{space.pk}/sponsors"
    live = client(manager).patch(f"{base}/{sponsor.pk}", {"blurb": "Live edit"}, format="json")
    assert live.status_code == 200 and _frozen(sponsor)["blurb"] == "Live edit"
    assert AuditLog.objects.filter(action="sponsor.updated", target_id=str(sponsor.pk)).count() == 1
    assert client(manager).post(f"{base}/{sponsor.pk}/archive").status_code == 200
    archived_at = _frozen(sponsor)["archived_at"]
    edited = client(manager).patch(f"{base}/{sponsor.pk}", {"blurb": "Corrected"}, format="json")
    assert edited.status_code == 200, edited.content
    row = _frozen(sponsor)
    assert (row["blurb"], row["archived_at"]) == ("Corrected", archived_at)
    refused = client(manager).post(f"{base}/{sponsor.pk}/charges", {"amount": "500"}, format="json")
    assert _code(refused) == (400, "sponsor_archived")
    assert Sponsor.objects.filter(pk=sponsor.pk).exists()


def test_an_expired_or_decided_pay_link_takes_no_second_claim():
    from tests.l5_local.test_pay_links import _accountless, _create, setup as link_setup

    space, manager, payer = link_setup("rcm-claim", "billing.pay_links", "billing.offline_claims")
    payment = _accountless(space, manager, payer)
    token = _create(space, manager, payment).json()["url"].rsplit("/", 1)[1]
    body = {"reference": "UTR-RCM-0001", "paid_on": timezone.localdate().isoformat()}
    first = APIClient().post(f"/api/v1/public/pay/{token}/claim", body, format="json")
    assert first.status_code == 201, first.content
    again = APIClient().post(f"/api/v1/public/pay/{token}/claim", {**body, "reference": "UTR-RCM-0002"}, format="json")
    assert _code(again) == (409, "claim_exists"), again.content
    assert PaymentClaim.objects.filter(payment=payment).count() == 1
    PaymentPayLink.objects.filter(payment=payment).update(expires_at=timezone.now() - timedelta(minutes=1))
    expired = APIClient().post(f"/api/v1/public/pay/{token}/claim", {**body, "reference": "UTR-RCM-0003"}, format="json")
    assert expired.status_code == 404, expired.content
    assert PaymentClaim.objects.filter(payment=payment).count() == 1


def test_shop_ready_and_receipt_on_orders_that_are_already_ready_collected_or_cancelled():
    from tests.shop.helpers import member, product, shop_manager, shop_space
    from tests.shop.test_flow_money_states_1_0_0 import SHOP, _desk_sale, _online_order, _paid, _post

    space = shop_space("rcm-shop", *SHOP)
    seller, buyer = shop_manager(space), member(space)
    _row, variant = product(space, seller, stock=20)
    base = "/api/v1/admin/shop/orders"
    ready = _paid(_online_order(space, buyer, variant))
    assert _post(seller, f"{base}/{ready.pk}/ready/").json()["status"] == "ready"
    cancelled = _online_order(space, buyer, variant)
    assert _post(seller, f"{base}/{cancelled.pk}/cancel/").json()["status"] == "cancelled"
    collected = _desk_sale(space, seller, variant)
    rows = {"ready": ready, "cancelled": cancelled, "collected": collected}
    before, audits = {k: _frozen(o) for k, o in rows.items()}, AuditLog.objects.count()
    seen = {k: _code(_post(seller, f"{base}/{o.pk}/ready/")) for k, o in rows.items()}
    assert seen == {"ready": (409, "order_not_collectable"), "cancelled": (409, "order_not_collectable"),
                    "collected": (409, "order_not_collectable")}, seen
    assert {k: _frozen(o) for k, o in rows.items()} == before and AuditLog.objects.count() == audits
    # The receipt can be mailed in every one of those states; another address than the order's needs a confirmation.
    mail = {"email": "buyer-rcm@example.test"}
    assert _code(_post(seller, f"{base}/{ready.pk}/receipt/", mail)) == (409, "confirm_other_address")
    sent = {k: _post(seller, f"{base}/{o.pk}/receipt/", {**mail, "confirm_other_address": True}).status_code
            for k, o in rows.items()}
    assert sent == {"ready": 200, "cancelled": 200, "collected": 200}, sent


def test_issue_missing_bills_command_only_touches_the_space_it_is_given():
    """The command runs per space: a second space's failed bill stays missing until it is named (tenancy), and a
    repeat run issues nothing (idempotent)."""
    from io import StringIO
    from unittest.mock import patch

    from django.core.management import call_command

    from apps.payments.models import Payment
    from apps.payments.services import create_payment
    from tests.billing_docs.test_r1_charge_hook import charge_inputs
    from tests.lock_order_tracker import track_lock_order

    made = {}
    for tag in ("a", "b"):
        with patch("apps.payments.documents.issue_bill", side_effect=RuntimeError("temporary failure")):
            made[tag] = create_payment(**charge_inputs("membership_term", f"rcm-bill-{tag}"))
    for payment in made.values():
        assert payment.documents.filter(kind="bill").count() == 0
    out = StringIO()
    with track_lock_order(extra_levels={Payment._meta.db_table: 5}) as traces:
        call_command("issue_missing_bills", makerspace_id=made["a"].makerspace_id, stdout=out)
    assert [(2, "makerspaces_makerspace"), (5, Payment._meta.db_table)] in traces
    assert "'issued': 1" in out.getvalue(), out.getvalue()
    assert made["a"].documents.filter(kind="bill").count() == 1
    assert made["b"].documents.filter(kind="bill").count() == 0
    out = StringIO()
    call_command("issue_missing_bills", makerspace_id=made["a"].makerspace_id, stdout=out)
    assert "'issued': 0" in out.getvalue(), out.getvalue()
    assert made["a"].documents.filter(kind="bill").count() == 1


def test_an_archived_shop_product_stays_editable_but_stays_archived():
    """Decision (RECOVER-MONEY): archiving stops SALES (the desk refuses the item); a catalogue correction is still
    allowed and never un-archives the product."""
    from apps.shop.models import ShopProduct
    from tests.shop.helpers import client as shop_client, product, shop_manager, shop_space
    from tests.shop.test_flow_money_states_1_0_0 import SHOP

    space = shop_space("rcm-prod", *SHOP)
    seller = shop_manager(space)
    row, _variant = product(space, seller, stock=4)
    url = f"/api/v1/admin/shop/products/{row.pk}/"
    assert shop_client(seller).patch(url, {"name": "Live rename"}, format="json").status_code == 200
    assert shop_client(seller).delete(url).status_code == 200
    archived_at = ShopProduct.objects.get(pk=row.pk).archived_at
    assert archived_at is not None
    late = shop_client(seller).patch(url, {"name": "Late rename"}, format="json")
    assert late.status_code == 200, late.content
    saved = ShopProduct.objects.get(pk=row.pk)
    assert (saved.name, saved.archived_at) == ("Late rename", archived_at)

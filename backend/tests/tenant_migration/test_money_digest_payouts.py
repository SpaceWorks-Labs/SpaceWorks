"""Event payouts take part in the capture-bound money fingerprint (backend-B08 F4)."""
from pathlib import Path
import re

import pytest
from django.apps import apps

from apps.tenant_migration import money_digest

# Money models that cannot make a stale dump pay or bill someone twice, with the reason.
NOT_NEEDED = {
    "DonationCampaign": "a goal and texts; the gifts themselves are fingerprinted",
    "DonationSettings": "settings", "DonorTaxDetail": "tax identity, no amount",
    "EventPayeeReview": "review of bank details, no amount", "EventPayeeRevision": "bank details, no amount",
    "EventPayoutCommandReceipt": "replay receipt of a command",
    "EventPayoutObligationRevision": "history; the obligation's version and amount are fingerprinted",
    "FinanceAttachment": "file metadata", "FinanceObjectCleanup": "file cleanup",
    "FinanceRetentionPolicy": "settings", "FinanceRetentionPolicyRevision": "settings history",
    "FinanceSweepCursor": "sweep position", "MakerspacePaymentSettings": "settings; keys never travel",
    "MakerspaceTaxSettings": "settings", "PaymentDisputeEvent": "history; the dispute is fingerprinted",
    "PaymentPayLink": "a link to a payment that is fingerprinted; it never travels",
    "PayoutEligibility": "history; the obligation carries the current state",
    "PayoutExportBatch": "a list handed to a bank, not a payment", "PayoutExportBatchItem": "same as its batch",
    "PlatformStripeConnectSettings": "deployment settings", "PriceDiscount": "price of future charges",
    "PriceOverride": "price of future charges", "PricingDefault": "price of future charges",
    "PricingDefaultLine": "price of future charges", "ProcessedStripeEvent": "provider replay receipt",
    "ReceiptAllocation": "splits a receipt; the obligation carries the approved amount",
    "ReceiptAllocationOverride": "same as the allocation", "ReceiptUse": "same as the allocation",
    "RefundPolicy": "settings; an owed refund is a fingerprinted case", "Sponsor": "contact, no amount",
    "SponsorEventLink": "link", "SponsorPerk": "text", "SponsorTier": "text and list price",
    "StripeConnectOAuthState": "sign-in state",
}


def _fingerprinted():
    folder = Path(money_digest.__file__).parent
    text = "".join(path.read_text(encoding="utf-8") for path in folder.glob("money_digest*.py"))
    return set(re.findall(r'"payments\.(\w+)"', text))


def test_every_money_model_is_fingerprinted_or_says_why_not():
    models = {model.__name__ for model in apps.get_app_config("payments").get_models()}
    assert models - _fingerprinted() == set(NOT_NEEDED)
    assert {"EventPayoutEntry", "EventPayoutObligation", "PayoutHold"} <= _fingerprinted()


@pytest.mark.django_db
def test_a_payout_after_the_freeze_moves_the_fingerprint():
    from uuid import uuid4

    from apps.payments.models import EventPayoutObligation
    from apps.tenant_migration.money_digest_payouts import payout_money_rows
    from tests.return_helpers import make_space

    space = make_space("payout-fingerprint")
    assert payout_money_rows(space.pk) == {}
    before = money_digest.money_fingerprint(space.pk)
    obligation = EventPayoutObligation.objects.create(
        makerspace=space, event_id_snapshot=1, event_title_snapshot="Hack day", source_uuid=uuid4(),
        source_decision_revision=1, currency="inr", approved_minor=150000)
    approved = money_digest.money_fingerprint(space.pk)
    EventPayoutObligation.objects.filter(pk=obligation.pk).update(state="settled")
    assert len({before, approved, money_digest.money_fingerprint(space.pk)}) == 3

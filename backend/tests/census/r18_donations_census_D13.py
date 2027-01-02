"""Round 18 (part f): donation views and the tax-receipt freeze, run against one seeded gift and pledge.

The member / staff / claim views look the row up first and read their `finance.*` / `billing.*` switch right after, so
each case seeds the gift (or pledge) its reader needs and reports the typed switch refusal for the toggled key. `freeze`
answers None either way for an empty profile, so it is observed by the settings table its on-phase body reads.
"""
from tests.census.r18_support_census_D13 import (
    APPS, actor, gated, ns, queried, request_of, seed_member, space_case,
)

FEATURES = ('finance.donations', 'finance.recurring_donations', 'finance.tax_exempt_receipts', 'billing.offline_claims')


def seed_gift(space):
    from django.utils import timezone
    from apps.payments.donations.models import Donation, DonationPledge
    seed_member(space)
    member = space._d13_member.user
    space._d13_gift = Donation.objects.create(
        makerspace=space, donor=member, donor_name='d13 giver', donor_email='d13-giver@example.test', amount='10.00',
        currency='inr', created_by=actor(), wants_tax_receipt=True, status='paid', paid_at=timezone.now())
    space._d13_pledge = DonationPledge.objects.create(
        makerspace=space, donor=member, donor_name='d13 giver', amount='10.00', currency='inr',
        starts_on=timezone.localdate(), next_due_on=timezone.localdate(), created_by=actor())


def _member_receipt(space, key):
    from apps.payments.donations.views_member import MemberTaxReceiptView
    request = ns(user=space._d13_member.user)
    return gated(lambda: MemberTaxReceiptView().get(request, space.pk, space._d13_gift.pk), key)


def _staff_receipt(space, key):
    from apps.payments.donations.views_staff import StaffTaxReceiptView
    return gated(lambda: StaffTaxReceiptView().get(request_of(), space.pk, space._d13_gift.pk), key)


def _claim_decision(space, key):
    from apps.payments.donations.views_staff_area import GiftClaimDecisionView
    view = GiftClaimDecisionView()
    view.confirm = True
    return gated(lambda: view.post(request_of(), space.pk, space._d13_gift.pk), key)


def _pledge_action(space, key):
    from apps.payments.donations.views_member import MemberPledgeActionView
    request = ns(user=space._d13_member.user, data={})
    return gated(lambda: MemberPledgeActionView().post(request, space.pk, space._d13_pledge.pk), key)


def _freeze(space, key):
    from django.db import transaction
    from apps.payments.donations.models import Donation, DonationSettings
    from apps.payments.donations.tax_receipts import freeze

    def run():
        with transaction.atomic():
            freeze(Donation.objects.get(pk=space._d13_gift.pk))
    return queried(run, DonationSettings._meta.db_table)


CASES = {
    'r18_member_receipt': space_case(APPS + 'payments/donations/views_member.py', 'MemberTaxReceiptView.get',
                                     ('feature:finance.donations', 'feature:finance.tax_exempt_receipts'),
                                     _member_receipt, features=FEATURES, seed=seed_gift),
    'r18_staff_receipt': space_case(APPS + 'payments/donations/views_staff.py', 'StaffTaxReceiptView.get',
                                    ('feature:finance.tax_exempt_receipts',), _staff_receipt, features=FEATURES,
                                    seed=seed_gift),
    'r18_claim_decision': space_case(APPS + 'payments/donations/views_staff_area.py', 'GiftClaimDecisionView.post',
                                     ('feature:billing.offline_claims',), _claim_decision, features=FEATURES,
                                     seed=seed_gift),
    'r18_pledge_action': space_case(APPS + 'payments/donations/views_member.py', 'MemberPledgeActionView.post',
                                    ('feature:finance.recurring_donations',), _pledge_action, features=FEATURES,
                                    seed=seed_gift),
    'r18_freeze': space_case(APPS + 'payments/donations/tax_receipts.py', 'freeze', ('feature:finance.donations',),
                             _freeze, features=FEATURES, seed=seed_gift),
}

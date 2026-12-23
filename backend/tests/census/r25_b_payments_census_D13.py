"""Round 22, lane B (`r25b`): `apps/payments` readers (documents, donations, offline claims, pay links, tax, budgets).

Same contract as rounds 15-21: the REAL reader runs for a `world` tenant on / off / restored (`reader_cycle`). The gift,
pledge, document and pay-link worlds are seeded once per tenant; a reader that spends its row (a perk reminder stamp)
resets only that stamp before each call. Django is imported lazily.
"""
from tests.census.r25_b_events_census_D13 import _ensure_children
from tests.census.r18_donations_census_D13 import FEATURES as DONATION_FEATURES, seed_gift
from tests.census.r18_support_census_D13 import (
    APPS, actor, fresh, gated, made_event, ns, queried, request_of, seed_member, space_case, value_case,
)

PAY = APPS + 'payments/'
DON = PAY + 'donations/'
BILLING = ('billing.documents',)


def _member_payment(space, **extra):
    from decimal import Decimal
    from apps.payments.donations.models import Donation
    from apps.payments.models import Payment
    seed_member(space) if not hasattr(space, '_d13_member') else None
    gift = Donation.objects.create(
        makerspace=space, donor=space._d13_member.user, donor_name='d13 giver', donor_email='d13-giver@example.test',
        amount='10.00', currency='inr', created_by=actor(), status='pending')
    return Payment.objects.create(
        makerspace=space, subject_type='donation', subject_id=gift.pk, member=space._d13_member.user, amount=Decimal('10.00'),
        currency='inr', created_by=actor(), subject_label='d13 r25b', provider='unclaimed', **extra)


def seed_document(space):
    from apps.payments.documents import issue_bill
    space._d13_r25b_payment = _member_payment(space)
    space._d13_r25b_document = issue_bill(space._d13_r25b_payment, actor=actor())


def _authorized_value(space, key):
    from apps.payments.document_delivery import authorized_document
    document = space._d13_r25b_document
    try:
        authorized_document({'document_id': document.pk, 'kind': document.kind}, makerspace_id=space.pk,
                            recipient_id=space._d13_member.user.pk)
    except Exception as exc:  # noqa: BLE001 - the typed DocumentDeliveryError is the switch-off answer
        return type(exc).__name__
    return 'document'


def _issue(space, key):
    """Whether the bill was issued for a payment that has no document yet."""
    from apps.payments.documents import issue_bill
    seed_member(space) if not hasattr(space, '_d13_member') else None
    return issue_bill(_member_payment(space), actor=actor()) is not None


def _document_eligible(space, key):
    from apps.payments.notifications_p2 import document_eligible, revision
    document = space._d13_r25b_document
    envelope = ns(source_id=document.pk, makerspace_id=space.pk, recipient_id=space._d13_member.user.pk,
                  audience='requester', event='document_issued', revision=revision(document.pk, document.issued_at))
    return bool(document_eligible(envelope))


def seed_gift_perk(space):
    from datetime import timedelta
    from django.utils import timezone
    from apps.payments.donations.models import Sponsor, SponsorPerk
    seed_gift(space)
    sponsor = Sponsor.objects.create(makerspace=space, name='d13 r25b sponsor')
    space._d13_r25b_perk = SponsorPerk.objects.create(
        makerspace=space, sponsor=sponsor, description='d13 r25b perk', due_on=timezone.localdate() + timedelta(days=1))


def _eligible(event, model_attr):
    def call(space, key):
        from apps.payments.donations.notices import eligible
        row = getattr(space, model_attr)
        envelope = ns(event=event, context={'row_id': row.pk}, makerspace_id=space.pk,
                      audience='staff' if event == 'perk_due' else 'requester', recipient_id=space._d13_member.user.pk)
        return bool(eligible(envelope))
    return call


def _raise_one(space, key):
    from unittest import mock
    from django.utils import timezone
    from apps.payments.donations import pledges
    with mock.patch.object(pledges, 'raise_period', return_value='raised'):
        return pledges.raise_one(space._d13_pledge.pk, timezone.localdate())


def _gift_status_tax(space, key):
    from apps.payments.donations.models import Donation
    from apps.payments.donations.serializers_public import gift_status
    gift = Donation.objects.get(pk=space._d13_gift.pk)
    gift.tax_receipt = {'number': 'D13-R25B'}
    return gift_status(gift, payment=ns(status='paid', documents=ns(filter=lambda **k: ns(
        order_by=lambda *a: ns(values_list=lambda *a, **k: ns(first=lambda: ''))))))['tax_receipt_number']


def _remind_perk(space, key):
    from django.utils import timezone
    from apps.payments.donations.models import SponsorPerk
    from apps.payments.donations.tasks import remind_perk
    SponsorPerk.objects.filter(pk=space._d13_r25b_perk.pk).update(reminded_on=None)
    return remind_perk(space._d13_r25b_perk.pk, timezone.localdate())


def seed_guest(space):
    from django.utils import timezone
    from apps.payments.donations.models import Donation, DonationPledge
    seed_member(space)
    space._d13_r25b_guest = Donation.objects.create(
        makerspace=space, donor=None, donor_name='d13 guest', donor_email='d13-guest@example.test', amount='10.00',
        currency='inr', created_by=actor(), wants_tax_receipt=False, status='pending')
    space._d13_r25b_guest_pledge = DonationPledge.objects.create(
        makerspace=space, donor=None, donor_name='d13 guest', amount='10.00', currency='inr',
        starts_on=timezone.localdate(), next_due_on=timezone.localdate(), created_by=actor())


def _gift_token(space):
    from apps.payments.donations.identity import STATUS_SALT, link_token
    return link_token(space._d13_r25b_guest, 'access_secret', STATUS_SALT)


def _invalid_link(function):
    """'refused' only for the donation views' own typed `donation_link_invalid` 404, else 'reached'."""
    try:
        function()
    except Exception as exc:  # noqa: BLE001 - what the view does after the switch is not this case's concern
        detail = getattr(exc, 'detail', None)
        return 'refused' if isinstance(detail, dict) and str(detail.get('code')) == 'donation_link_invalid' else 'reached'
    return 'reached'


def _coded(function, code):
    try:
        function()
    except Exception as exc:  # noqa: BLE001 - what the view does after the switch is not this case's concern
        detail = getattr(exc, 'detail', None)
        return 'refused' if isinstance(detail, dict) and str(detail.get('code')) == code else 'reached'
    return 'reached'


def _guest_gift(space, key):
    from apps.payments.donations.views_guest import _gift
    return _invalid_link(lambda: _gift(_gift_token(space)))


def _guest_pledge(space, key):
    from apps.payments.donations.identity import PLEDGE_SALT, link_token
    from apps.payments.donations.views_guest import _pledge
    return _invalid_link(lambda: _pledge(link_token(space._d13_r25b_guest_pledge, 'manage_secret', PLEDGE_SALT)))


def _guest_claim(space, key):
    from apps.payments.donations.views_guest import GuestGiftClaimView
    return gated(lambda: GuestGiftClaimView().post(ns(data={}), _gift_token(space)), key)


def _guest_tax(space, key):
    from apps.payments.donations.views_guest import GuestTaxReceiptView
    return gated(lambda: GuestTaxReceiptView().get(ns(), _gift_token(space)), key)


def _member_receipt(space, key):
    from apps.payments.donations.views_member import MemberTaxReceiptView
    _ensure_children(space, 'finance.donations', ('finance.tax_exempt_receipts',))
    return gated(lambda: MemberTaxReceiptView().get(ns(user=space._d13_member.user), space.pk, space._d13_gift.pk), key)


def _sponsor_wall(space, key):
    from apps.payments.donations.views_public import EventSponsorWallView
    event = space._d13_event
    return gated(lambda: EventSponsorWallView().get(ns(), space.slug, event.public_token), key)


def seed_event_world(space):
    made_event(space)


def seed_loan(space):
    from tests.return_helpers import make_issued_request, make_product
    space._d13_r25b_loan = make_issued_request(space, actor(), [(make_product(space, 'd13 r25b loan'), 1)])


def _loan_payload(space, key):
    from apps.payments.pricing.loan_charges_payload import loan_charges_payload
    payload = loan_charges_payload(space._d13_r25b_loan, actor())
    return {'feature:loans.fee_waivers': payload['waivers_enabled'],
            'feature:charges.pricing': payload['pricing_enabled']}[key]


def _member_claim(space, key):
    from apps.payments.views_offline import MemberPaidClaimView
    request = ns(user=space._d13_member.user, data={})
    return gated(lambda: MemberPaidClaimView().post(request, space.pk, space._d13_r25b_payment.pk), key)


def seed_member_payment(space):
    seed_member(space)
    space._d13_r25b_payment = _member_payment(space)


def seed_pay_link(space):
    from decimal import Decimal
    from apps.payments import pay_links
    from apps.payments.models import Payment
    payment = Payment.objects.create(makerspace=space, subject_type='donation', subject_id=0, member=None,
                                     amount=Decimal('10.00'), currency='inr', created_by=actor(), subject_label='d13 r25b',
                                     provider='unclaimed')
    space._d13_r25b_link = pay_links.create_link(actor=actor(), makerspace_id=space.pk, payment_id=payment.pk)[1]


def _live_link(space, key):
    from apps.payments.views_pay_links import live_link
    return _coded(lambda: live_link(space._d13_r25b_link), 'pay_link_invalid')


def _link_claim(space, key):
    from apps.payments.views_pay_links import PublicPayLinkClaimView
    return gated(lambda: PublicPayLinkClaimView().post(ns(data={}), space._d13_r25b_link), key)


def seed_gst(space):
    from apps.payments.tax.models_tax import MakerspaceTaxSettings
    MakerspaceTaxSettings.objects.update_or_create(makerspace=space, defaults={
        'mode': 'gst_india', 'gstin': '27AAPFU0939F1ZV'})


def _gstr1(space, key):
    from django.urls import reverse
    response = space._d13_settings_client.get(reverse('billing-tax-gstr1-json', args=(space.pk,)),
                                              HTTP_X_MAKERSPACE_ID=str(space.pk))
    assert response.status_code < 500, response.status_code
    return response.status_code


def seed_gift_event(space):
    seed_gift(space)
    made_event(space)


CASES = {
    'r25b_authorized_document': value_case(PAY + 'document_delivery.py', 'authorized_document',
                                           ('feature:billing.documents',), _authorized_value,
                                           lambda key, on: 'document' if on else 'DocumentDeliveryError',
                                           features=BILLING, seed=seed_document),
    'r25b_document_issue': value_case(PAY + 'documents.py', '_issue', ('feature:billing.documents',), _issue,
                                      lambda key, on: on, features=BILLING, seed=seed_member),
    'r25b_document_eligible': value_case(PAY + 'notifications_p2.py', 'document_eligible', ('feature:billing.documents',),
                                         _document_eligible, lambda key, on: on, features=BILLING, seed=seed_document),
    'r25b_eligible_sponsors': value_case(DON + 'notices.py', 'eligible', ('feature:finance.sponsors',),
                                         _eligible('perk_due', '_d13_r25b_perk'), lambda key, on: on,
                                         features=DONATION_FEATURES + ('finance.sponsors',), seed=seed_gift_perk),
    'r25b_eligible_donations': value_case(DON + 'notices.py', 'eligible', ('feature:finance.donations',),
                                          _eligible('donation_received', '_d13_gift'), lambda key, on: on,
                                          features=DONATION_FEATURES, seed=seed_gift),
    'r25b_eligible_recurring': value_case(DON + 'notices.py', 'eligible', ('feature:finance.recurring_donations',),
                                          _eligible('pledge_due', '_d13_gift'), lambda key, on: on,
                                          features=DONATION_FEATURES, seed=seed_gift),
    'r25b_raise_one': value_case(DON + 'pledges.py', 'raise_one', ('feature:finance.recurring_donations',), _raise_one,
                                 lambda key, on: 'raised' if on else None,
                                 features=DONATION_FEATURES + ('charges.enabled', 'charges.donations'), seed=seed_gift),
    'r25b_gift_status': value_case(DON + 'serializers_public.py', 'gift_status',
                                   ('feature:finance.tax_exempt_receipts',), _gift_status_tax,
                                   lambda key, on: 'D13-R25B' if on else '', features=DONATION_FEATURES, seed=seed_gift),
    'r25b_remind_perk': value_case(DON + 'tasks.py', 'remind_perk', ('feature:finance.sponsors',), _remind_perk,
                                   lambda key, on: on, features=DONATION_FEATURES + ('finance.sponsors',),
                                   seed=seed_gift_perk),
    'r25b_guest_gift': space_case(DON + 'views_guest.py', '_gift', ('feature:finance.donations',), _guest_gift,
                                  features=DONATION_FEATURES, seed=seed_guest),
    'r25b_guest_pledge': space_case(DON + 'views_guest.py', '_pledge', ('feature:finance.recurring_donations',),
                                    _guest_pledge, features=DONATION_FEATURES, seed=seed_guest),
    'r25b_guest_claim': space_case(DON + 'views_guest.py', 'GuestGiftClaimView.post', ('feature:billing.offline_claims',),
                                   _guest_claim, features=DONATION_FEATURES, seed=seed_guest),
    'r25b_guest_tax': space_case(DON + 'views_guest.py', 'GuestTaxReceiptView.get',
                                 ('feature:finance.tax_exempt_receipts',), _guest_tax, features=DONATION_FEATURES,
                                 seed=seed_guest),
    'r25b_member_receipt': space_case(DON + 'views_member.py', 'MemberTaxReceiptView.get', ('feature:finance.donations',),
                                      _member_receipt, features=DONATION_FEATURES, seed=seed_gift),
    'r25b_sponsor_wall': space_case(DON + 'views_public.py', 'EventSponsorWallView.get', ('feature:finance.sponsors',),
                                    _sponsor_wall, modules=('events',), features=DONATION_FEATURES + ('finance.sponsors',),
                                    seed=seed_event_world),
    'r25b_loan_waivers': value_case(PAY + 'pricing/loan_charges_payload.py', 'loan_charges_payload',
                                    ('feature:loans.fee_waivers',), _loan_payload, lambda key, on: on,
                                    features=('loans.fee_waivers',), modules=('request_workflow',), seed=seed_loan),
    'r25b_loan_pricing': value_case(PAY + 'pricing/loan_charges_payload.py', 'loan_charges_payload',
                                    ('feature:charges.pricing',), _loan_payload, lambda key, on: on,
                                    features=('charges.pricing',), modules=('request_workflow',), seed=seed_loan),
    'r25b_member_claim': space_case(PAY + 'views_offline.py', 'MemberPaidClaimView.post',
                                    ('feature:billing.offline_claims',), _member_claim,
                                    features=DONATION_FEATURES, seed=seed_member_payment),
    'r25b_live_link': space_case(PAY + 'pay_links.py', 'require_live_link', ('feature:billing.pay_links',), _live_link,
                                 features=('billing.pay_links',), seed=seed_pay_link),
    'r25b_link_claim': space_case(PAY + 'views_pay_links.py', 'PublicPayLinkClaimView.post',
                                  ('feature:billing.offline_claims',), _link_claim,
                                  features=('billing.pay_links', 'billing.offline_claims'), seed=seed_pay_link),
    'r25b_gstr1': value_case(PAY + 'views_tax.py', 'Gstr1JsonView.get', ('feature:billing.tax',), _gstr1,
                             lambda key, on: 200 if on else 409, features=('billing.tax',), seed=seed_gst),
}

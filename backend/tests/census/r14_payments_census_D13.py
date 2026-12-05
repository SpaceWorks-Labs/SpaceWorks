"""Round 14: payments readers whose switch is a single capability (or module) read, run directly."""
from types import SimpleNamespace

from tests.census.r14_support_census_D13 import D, feat, fresh, none_or_zero, ok_or, raised, truthy

PAY = 'apps/payments/'
BILLING = ('feature:billing.collection_sheet', 'feature:billing.disputes', 'feature:billing.offline_claims',
           'feature:billing.pay_links', 'feature:finance.ledger')
DONATION_KEYS = ('feature:billing.offline_claims', 'feature:finance.donations', 'feature:finance.recurring_donations',
                 'feature:finance.sponsors', 'feature:finance.tax_exempt_receipts')


def _capability(space, key):
    from apps.payments.l5_gates import require_capability
    return raised(lambda: require_capability(fresh(space), feat(key)))


def _donation_feature(space, key):
    from apps.payments.donations.gates import require_feature
    return raised(lambda: require_feature(fresh(space), feat(key)))


def _fundraising(space, key):
    from django.db import transaction
    from apps.payments.donations.gates import require_fundraising_locked

    def run():
        with transaction.atomic():
            if feat(key) == 'billing.offline_claims':
                return require_fundraising_locked(fresh(space), features=(feat(key),))
            return require_fundraising_locked(fresh(space), feat(key))
    return raised(run)


def _staff_space(space, key):
    from apps.payments.donations.gates import staff_space
    from tests.census.usage_world_census_D13 import actor
    return raised(lambda: staff_space(actor(), space.pk, feat(key)))


def _public_space(space, key):
    from apps.payments.donations.gates import public_space
    return raised(lambda: public_space(space.slug, feat(key)))


def _require_pricing(space, key):
    from apps.payments.pricing.http import require_pricing
    return raised(lambda: require_pricing(fresh(space)))


def _domain(key):
    from apps.payments.pricing.components import DOMAIN_MODULES
    return next(domain for domain, module in DOMAIN_MODULES.items() if module == key)


def _require_domain(space, key):
    from apps.payments.pricing.http import require_domain
    return raised(lambda: require_domain(fresh(space), _domain(key)))


def _rate_card(space, key):
    from apps.payments.pricing.rates import RateCard
    return RateCard(fresh(space), 'shop').enabled


def _tax_enabled(space, key):
    from apps.payments.serializers_tax import TaxSettingsSerializer
    return TaxSettingsSerializer().get_enabled(SimpleNamespace(makerspace=fresh(space)))


def _cancel_tickets(space, key):
    from apps.payments.refund_ticket_cancel import EVENT_SUBJECTS, require_cancel_tickets_allowed
    case = SimpleNamespace(payment=SimpleNamespace(makerspace=fresh(space), subject_type=EVENT_SUBJECTS[0]))
    return raised(lambda: require_cancel_tickets_allowed(case))


def _wall(space, key):
    from apps.payments.donations.wall import wall
    result = wall(fresh(space))
    return None if result is None else len(result)


def _seed_event(space):
    from tests.events.checkin_helpers import make_event
    make_event(space)


def _event_wall(space, key):
    from apps.events.models import Event
    from apps.payments.donations.wall import event_wall
    result = event_wall(Event.objects.select_related('makerspace').get(makerspace=space))
    return None if result is None else len(result)


def _all_charge_switches(space, key):
    from apps.payments.views_loan_charges import _all_charge_switches
    return raised(lambda: _all_charge_switches(SimpleNamespace(makerspace=fresh(space))))


def _waivers_on(space, key):
    from apps.payments.views_loan_charges import _waivers_on
    return raised(lambda: _waivers_on(SimpleNamespace(makerspace=fresh(space))))


CASES = {
    'l5_capability': D((PAY + 'l5_gates.py', 'require_capability'), BILLING, _capability, ok_or('NotFound')),
    'donation_feature': D((PAY + 'donations/gates.py', 'require_feature'), DONATION_KEYS, _donation_feature,
                          ok_or('FeatureOff')),
    'fundraising_locked': D((PAY + 'donations/gates.py', 'require_fundraising_locked'),
                            ('feature:finance.recurring_donations', 'feature:finance.sponsors',
                             'feature:billing.offline_claims'), _fundraising, ok_or('SurfaceOff'),
                            features=('finance.donations',)),
    'donation_staff_space': D((PAY + 'donations/gates.py', 'staff_space'),
                              ('feature:finance.recurring_donations', 'feature:finance.sponsors'), _staff_space,
                              ok_or('FeatureOff')),
    'donation_public_space': D((PAY + 'donations/gates.py', 'public_space'), ('feature:finance.sponsors',),
                               _public_space, ok_or('FeatureOff')),
    'require_pricing': D((PAY + 'pricing/http.py', 'require_pricing'), ('feature:charges.pricing',), _require_pricing,
                         ok_or('PricingDisabled')),
    'require_domain': D((PAY + 'pricing/http.py', 'require_domain'),
                        ('bookings', 'events', 'machines', 'membership', 'request_workflow', 'shop'), _require_domain,
                        ok_or('PricingDomainUnknown')),
    'rate_card': D((PAY + 'pricing/rates.py', 'RateCard.__init__'), ('feature:charges.pricing',), _rate_card, truthy),
    'tax_enabled': D((PAY + 'serializers_tax.py', 'TaxSettingsSerializer.get_enabled'), ('feature:billing.tax',),
                     _tax_enabled, truthy),
    'cancel_tickets': D((PAY + 'refund_ticket_cancel.py', 'require_cancel_tickets_allowed'),
                        ('feature:events.refund_cancels_tickets',), _cancel_tickets, ok_or('RefundNotAllowed')),
    'sponsor_wall': D((PAY + 'donations/wall.py', 'wall'), ('feature:finance.sponsors',), _wall, none_or_zero),
    'event_sponsor_wall': D((PAY + 'donations/wall.py', 'event_wall'), ('feature:finance.sponsors',), _event_wall,
                            none_or_zero, seed=_seed_event),
    'all_charge_switches': D((PAY + 'views_loan_charges.py', '_all_charge_switches'), ('feature:charges.pricing',),
                             _all_charge_switches, ok_or('PricingDisabled')),
    'waivers_on': D((PAY + 'views_loan_charges.py', '_waivers_on'), ('feature:loans.fee_waivers',), _waivers_on,
                    ok_or('PricingDisabled')),
}

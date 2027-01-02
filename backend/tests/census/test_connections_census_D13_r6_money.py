"""Round 6, held cells 182 / 196: ownerless money readers (finance.donations, billing.maker_checker) both ways.

Each real reader runs for an exact decided outcome while its switch is flipped through the audited settings writer
(`set_feature` asserts the single `makerspace.features_changed` audit and the exact before/after lists).
"""
from decimal import Decimal

from django.db import transaction
import pytest
from rest_framework.exceptions import APIException

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.payments.donations import gates, nonprofit
from apps.payments.donations.models import DonationSettings
from apps.shop import services_cash
from apps.shop.models import ShopCashSession
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_payments_ledger, pytest.mark.area_shop]
GATES = {('apps/payments/donations/gates.py', name) for name in ('public_space', 'staff_space')}
LOCKED = {('apps/payments/donations/gates.py', 'require_fundraising_locked')}
DONATIONS = {'finance.donations', 'charges.enabled', 'charges.donations'}


def outcome(call):
    try:
        return ('ok', call().pk)
    except APIException as refusal:
        return (refusal.status_code, dict(refusal.detail))


def test_donation_gates_and_public_entry_read_the_donations_master_both_ways():
    space = world('d13-r6-donations', {'payments'}, features=DONATIONS)
    root = User.objects.get(username='d13-settings-root')
    settings = DonationSettings.for_makerspace(space)
    settings.is_nonprofit = True
    settings.save()
    feature_off = {'detail': 'This feature is turned off here.', 'code': 'feature_disabled', 'key': 'finance.donations'}
    locked_off = {'detail': 'finance.donations is turned off for this makerspace.', 'code': 'feature_disabled',
                  'feature': 'finance.donations'}

    def locked():
        space.refresh_from_db()
        with transaction.atomic():
            return gates.require_fundraising_locked(space)

    def gates_read():
        space.refresh_from_db()
        return [outcome(lambda: gates.public_space(space.slug)),
                outcome(lambda: gates.staff_space(root, space.pk, gates.DONATIONS))]

    reader_cycle(space, 'feature:finance.donations', gates_read,
                 expected_on=[('ok', space.pk)] * 2, expected_off=[(404, feature_off)] * 2, readers=GATES)
    # `require_fundraising_locked` reads the master twice: line 98 `require_feature_locked(space, DONATIONS)` and line 99
    # `feature_enabled(space, key)` (key defaults to the same switch), so with the switch off line 98 refuses first and line 99
    # is shadowed by it (`shadow_cycle`: line 99 must read its operand while on and must NOT run while off).
    from tests.census.shadow_census_D13 import shadow_cycle
    shadow_cycle(space, 'feature:finance.donations', lambda sp, asked: outcome(locked), expected_on=('ok', space.pk),
                 expected_off=(404, locked_off), readers=LOCKED)

    def entry_read():
        space.refresh_from_db()
        return nonprofit.donate_entry_enabled(space)

    reader_cycle(space, 'feature:finance.donations', entry_read, expected_on=True, expected_off=False,
                 readers={('apps/payments/donations/nonprofit.py', 'donate_entry_enabled')})
    assert DonationSettings.objects.get(makerspace=space).is_nonprofit is True


def test_cash_close_proposes_a_second_check_only_while_maker_checker_is_on():
    space = world('d13-r6-cash', {'shop', 'payments'}, features={'billing.maker_checker'})
    root = User.objects.get(username='d13-settings-root')

    def close_session():
        space.refresh_from_db()
        row = ShopCashSession.objects.create(makerspace=space, currency='inr', opened_by=root, opening_float=10)
        before = AuditLog.objects.count()
        closed = services_cash.close_cash(row, actor=root, counted_cash='12')
        actions = list(AuditLog.objects.order_by('pk').values_list('action', flat=True)[before:])
        result = (closed.status, closed.confirmed_by_id, closed.expected_cash, closed.variance, actions)
        # Leave no unfinished cash-up behind so the next phase may open its own.
        ShopCashSession.objects.filter(pk=row.pk).delete()
        return result

    proposed = ('closing', None, Decimal('10'), Decimal('2'), ['shop.cash_session_close_proposed'])
    finished = ('closed', root.pk, Decimal('10'), Decimal('2'), ['shop.cash_session_closed'])
    reader_cycle(space, 'feature:billing.maker_checker', close_session, expected_on=proposed, expected_off=finished,
                 readers={('apps/shop/services_cash.py', 'close_cash')})

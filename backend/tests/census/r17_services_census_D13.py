"""Round 17 (part b): service / guard readers - local-staff `before=` hooks, stand-in value readers, payments and loans."""
from datetime import date

from tests.census.r17_support_census_D13 import (
    APPS, D, actor, empty_list, feat, fresh, from_gate, gated, invalid, made_staff, ns, quiet, reach, request_of,
    sentinel, space_case, value_case,
)
from tests.census.r15_support_census_D13 import CaseStop, machine_row, seed_machine
from tests.census.r17_support_census_D13 import made_event
from tests.census.r18_support_census_D13 import queried
from tests.census.r18_support_census_D13 import queried as reach_query


def seed_machine_manager(space):
    made_staff(space, 'machine_manager')


def seed_inventory_manager(space):
    made_staff(space, 'inventory_manager')


def seed_staff_and_member(space):
    from tests.accounts.account_factories import make_membership
    from tests.census.usage_world_census_D13 import person
    made_staff(space, 'machine_manager')
    space._d13_member = make_membership(person('d13-r17-member'), space)


def seed_booking(space):
    from tests.accounts.deletion_factories import booking
    from tests.census.usage_world_census_D13 import person
    space._d13_booking = booking(person('d13-r17-booker'), space)


def _refuse_actor(space, key):
    from apps.admin_api.bulk_decision_gates import refuse_actor
    return gated(lambda: refuse_actor(space._d13_staff, feat(key)), key)


def _membership_for_manager(space, key):
    from apps.admin_api.views_member_capabilities import _membership_for_manager
    return gated(lambda: _membership_for_manager(space._d13_staff, space._d13_member.pk), key)


def _member_view(view, method):
    def call(space, key):
        from apps.admin_api import views_member_capabilities as module
        instance = getattr(module, view)()
        return gated(lambda: getattr(instance, method)(request_of_data(), space._d13_member.pk), key)
    return call


def request_of_data():
    request = request_of()
    request.data = {}
    return request


def _set_archived(space, key):
    from django.db import transaction
    from apps.admin_api.views_membership_plan_archive import _set_archived

    def run():
        with transaction.atomic():
            _set_archived(actor(), ns(makerspace_id=space.pk, pk=0), True)
    return gated(run, key)


def _booking_facts(space, key):
    from rest_framework.exceptions import NotFound
    from apps.operations.related_facts import booking_facts
    try:
        return booking_facts(actor(), space.pk, space._d13_booking.pk).get('arrival') is not None
    except NotFound:
        return False


def _public_catalogue(space, key):
    from apps.makerspaces.public_site import require_public_catalogue
    return gated(lambda: require_public_catalogue(fresh(space)), key)


def _offers_inventory(space, key):
    from apps.inventory.public_offers import _inventory
    return bool(_inventory(fresh(space)))


def _venue_fee(space, key):
    from apps.payments.event_linked_finance import _venue_fee
    return _venue_fee(fresh(space), None, False) is not None


def _discount_candidates(space, key):
    from apps.payments.pricing.discounts import candidates
    return empty_list(lambda: candidates(fresh(space), 'loans', actor(), now='x'))


def _receipts_available(space, key):
    from apps.payments.donations.nonprofit import receipts_available
    row = {'scheme': 'in_80g', 'number': 'D13', 'valid_from': '', 'valid_until': ''}
    return bool(receipts_available(fresh(space), ns(is_nonprofit=True, tax_exemptions=[row]), date(2026, 1, 15)))


def _submitted_digest(space, key):
    from apps.payments.pricing.submit_guard import check_submitted_digest
    request = ns(data={'quote_digest': 'd13'}, user=None)
    return sentinel(lambda: check_submitted_digest(request, fresh(space), 'd13-domain', None, {}), None)


def _admission_payments(space, key):
    from apps.payments.admission_access import admission_payment_queryset
    return not admission_payment_queryset(actor(), space.pk).query.is_empty()


def _public_quote(space, key):
    from apps.payments.pricing.components import DOMAIN_MODULES
    from apps.payments.pricing.public_quote import public_quote
    domain = next(name for name, module in DOMAIN_MODULES.items() if module == key)
    return from_gate(lambda: public_quote(fresh(space), domain, None, {}), 'public_quote')


def _constituents(space, key):
    from apps.integrations.models_contract import NotificationEnvelope
    from apps.integrations.notification_digest import constituents
    summary = NotificationEnvelope(makerspace=fresh(space), recipient=actor(), feature='d13',
                                   context={'envelope_ids': [0]})
    return queried(lambda: constituents(summary), NotificationEnvelope._meta.db_table)


def _sender_for_event(space, key):
    from apps.integrations.models_org_sender import OrganizationEmailSender
    from apps.integrations.org_sender import sender_for_event
    return queried(lambda: sender_for_event(space._d13_event.pk, fresh(space)), OrganizationEmailSender._meta.db_table)


def _segment_members(space, key):
    from apps.notifications.broadcasts import segment_members
    return invalid(lambda: segment_members(fresh(space), {'machine_type_id': 1}))


def _meter_discover(space, key):
    from datetime import timezone as zones
    from django.utils import timezone
    from apps.maintenance.models import MaintenanceSchedule
    from apps.maintenance.reminders_meters import discover
    return queried(lambda: list(discover(fresh(space), timezone.now(), 1, zones.utc)), MaintenanceSchedule._meta.db_table)


def _meter_due(space, key):
    from django.utils import timezone
    from apps.machines.models import MachineUsageEntry
    from apps.maintenance.meters import meter_due
    from apps.maintenance.models import MaintenanceSchedule
    schedule = MaintenanceSchedule(trigger='hours', machine=machine_row(space), meter_started_at=timezone.now())
    return queried(lambda: meter_due(schedule), MachineUsageEntry._meta.db_table)


def _repair_telegram(space, key):
    from apps.maintenance.repairs.channels import _telegram
    return _telegram(fresh(space), ns(telegram_chat_id='1'), 'd13-ref').failure_code


def _telegram_expect(key, on):
    return 'telegram_unconfigured' if on else 'telegram_off'


def _shop_draft(space, key):
    from unittest import mock
    from apps.shop.models import ShopVariant
    from apps.shop.reorder import _draft
    with mock.patch('apps.payments.pricing.build_shop.label_for', side_effect=CaseStop('stop before the row')):
        return reach_query(lambda: _draft(fresh(space), ShopVariant(pk=0)), 'procurement_tobuyitem')


def _machine_rows(space, key):
    from apps.inventory.consumables import _machine_rows
    from apps.machines.models import Machine
    from tests.census.r18_support_census_D13 import actor, queried
    return queried(lambda: _machine_rows(actor(), fresh(space)), Machine._meta.db_table)


def _consumable_pools(space, key):
    from apps.inventory.consumables import _pools
    from apps.machines.models import MachineConsumablePool
    from tests.census.r18_support_census_D13 import actor, queried
    return queried(lambda: _pools(actor(), fresh(space)), MachineConsumablePool._meta.db_table)


def _allowance(space, key):
    from apps.bookings.included_hours_ledger import IncludedHoursUsage, allowance_minutes
    term = ns(plan=ns(makerspace=fresh(space), included_machine_hours=2))
    return bool(allowance_minutes(term, IncludedHoursUsage.Kind.MACHINE))


def _require_certification(space, key):
    from unittest import mock
    from apps.bookings.models import BookableSpace
    from apps.bookings.services_bookings import _require_certification
    from apps.machines.models import MachineType
    room = BookableSpace(makerspace=fresh(space), machine_type=MachineType(pk=999999, name='d13'))
    # The grant lookup is what lies past the switch; it is stopped there.
    with mock.patch('apps.machines.access_grants.require_type_access', side_effect=lambda *a, **k: _stop()):
        return quiet(lambda: _require_certification(room, actor(), actor(), ''))


def _stop():
    raise CaseStop('stop at the grant check')


def _read_source(space, key):
    from apps.admin_api.import_sources import read_source, sheets
    validated = {'source': sheets.SOURCE_SHEET, 'url': ''}
    return reach(lambda: read_source(validated, fresh(space), feat(key), max_bytes=1, max_rows=1), key)


def _guest_wallet_platforms(space, key):
    from datetime import timedelta
    from unittest import mock
    from django.utils import timezone
    from apps.card_designs.wallet.guest import platforms_for
    from apps.makerspaces.models import GuestPass
    guest_pass = GuestPass(makerspace=fresh(space), status=GuestPass.LIVE_STATUSES[0],
                           valid_until=timezone.now() + timedelta(days=1))
    # No wallet credentials and no holder here: both are stubbed, the switch lines and the pass's own fields are real.
    with mock.patch('apps.card_designs.wallet.guest.configured_platforms', side_effect=lambda space: ('apple',)), \
            mock.patch('apps.card_designs.wallet.guest._holder_can_use', side_effect=lambda guest_pass: True):
        return empty_list(lambda: platforms_for(guest_pass))


CASES = {
    'r17_refuse_actor': space_case(APPS + 'admin_api/bulk_decision_gates.py', 'refuse_actor',
                                   ('bookings', 'events', 'request_workflow'), _refuse_actor,
                                   seed=seed_machine_manager),
    'r17_booking_facts': value_case(APPS + 'operations/related_facts.py', 'booking_facts', ('feature:bookings.checkin',),
                                    _booking_facts, modules=('bookings',), seed=seed_booking),
    'r17_membership_manager': space_case(APPS + 'admin_api/views_member_capabilities.py', '_membership_for_manager',
                                         ('membership',), _membership_for_manager, seed=seed_staff_and_member),
    'r17_capabilities_patch': space_case(APPS + 'admin_api/views_member_capabilities.py',
                                         'AdminMembershipCapabilitiesView.patch', ('membership',),
                                         _member_view('AdminMembershipCapabilitiesView', 'patch'),
                                         seed=seed_staff_and_member),
    'r17_verify_post': space_case(APPS + 'admin_api/views_member_capabilities.py', 'AdminMembershipVerifyView.post',
                                  ('membership',), _member_view('AdminMembershipVerifyView', 'post'),
                                  seed=seed_staff_and_member),
    'r17_unverify_post': space_case(APPS + 'admin_api/views_member_capabilities.py',
                                    'AdminMembershipUnverifyView.post', ('membership',),
                                    _member_view('AdminMembershipUnverifyView', 'post'), seed=seed_staff_and_member),
    'r17_plan_archive': space_case(APPS + 'admin_api/views_membership_plan_archive.py', '_set_archived',
                                   ('membership',), _set_archived),
    'r17_public_catalogue': space_case(APPS + 'makerspaces/public_site.py', 'require_public_catalogue',
                                       ('feature:loans.enabled',), _public_catalogue, modules=('public_inventory',)),
    'r17_offers_inventory': value_case(APPS + 'inventory/public_offers.py', '_inventory', ('feature:loans.enabled',),
                                       _offers_inventory, modules=('public_inventory',)),
    'r17_venue_fee': value_case(APPS + 'payments/event_linked_finance.py', '_venue_fee',
                                ('feature:events.venue_fees',), _venue_fee, modules=('events',)),
    'r17_discount_candidates': space_case(APPS + 'payments/pricing/discounts.py', 'candidates',
                                          ('feature:charges.discounts',), _discount_candidates),
    'r17_receipts_available': value_case(APPS + 'payments/donations/nonprofit.py', 'receipts_available',
                                         ('feature:finance.tax_exempt_receipts',), _receipts_available),
    'r17_submitted_digest': space_case(APPS + 'payments/pricing/submit_guard.py', 'check_quote_digest',
                                       ('feature:charges.pricing',), _submitted_digest),
    'r17_admission_payments': value_case(APPS + 'payments/admission_access.py', 'admission_payment_queryset',
                                         ('membership',), _admission_payments),
    'r17_public_quote': space_case(APPS + 'payments/pricing/public_quote.py', 'public_quote',
                                   ('request_workflow', 'machines', 'bookings', 'events', 'membership', 'shop'),
                                   _public_quote),
    'r17_digest_constituents': space_case(APPS + 'integrations/notification_digest.py', 'constituents',
                                          ('feature:notifications.digests',), _constituents),
    'r17_sender_for_event': space_case(APPS + 'integrations/org_sender.py', 'sender_for_event',
                                       ('feature:events.organization_sender',), _sender_for_event, modules=('events',),
        seed=made_event),
    'r17_segment_members': space_case(APPS + 'notifications/broadcasts.py', 'segment_members', ('machines',),
                                      _segment_members),
    'r17_meter_discover': space_case(APPS + 'maintenance/reminders_meters.py', 'discover',
                                     ('feature:maintenance.meters',), _meter_discover),
    'r17_meter_due': space_case(APPS + 'maintenance/meters.py', 'meter_due', ('feature:maintenance.meters',),
                                _meter_due,
        seed=seed_machine),
    'r17_repair_telegram': D((APPS + 'maintenance/repairs/channels.py', '_telegram'), ('telegram',), _repair_telegram,
                             _telegram_expect),
    'r17_shop_draft': space_case(APPS + 'shop/reorder.py', '_draft', ('feature:inventory.tobuy',), _shop_draft),
    'r17_machine_rows': space_case(APPS + 'inventory/consumables.py', '_machine_rows', ('machines',), _machine_rows),
    'r17_consumable_pools': space_case(APPS + 'inventory/consumables.py', '_pools', ('machine_service',),
                                       _consumable_pools),
    'r17_allowance_minutes': value_case(APPS + 'bookings/included_hours_ledger.py', 'allowance_minutes', ('machines',),
                                        _allowance),
    'r17_require_certification': space_case(APPS + 'bookings/services_bookings.py', '_require_certification',
                                            ('machines',), _require_certification),
    'r17_read_source': space_case(APPS + 'admin_api/import_sources.py', 'read_source',
                                  ('feature:membership.id_programmes_import_sheets', 'feature:membership.import_sheets'),
                                  _read_source),
    'r17_guest_wallet': space_case(APPS + 'card_designs/wallet/guest.py', 'platforms_for',
                                   ('feature:membership.wallet_passes',), _guest_wallet_platforms,
                                   modules=('membership',), features=('membership.guest_passes',)),
}

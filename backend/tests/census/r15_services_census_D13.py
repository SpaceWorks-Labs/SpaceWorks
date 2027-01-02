"""Round 15: services, helpers and view guards (notifications, kiosk, vendors, packs, exports, donations, events)."""
from types import SimpleNamespace

from tests.census.r14_support_census_D13 import ok_or, raised
from tests.census.r15_support_census_D13 import (
    D, actor, feat, fresh, gated, http_gated, request_of, seed_event, space_case,
)
from tests.census.r18_support_census_D13 import seed_member


def _slack(space, key):
    from apps.integrations.notification_slack_views import configuration
    return gated(lambda: configuration(space.pk, 'slack'), key)


def _closed_notice(space, key):
    from unittest import mock
    from apps.makerspaces import folded_capabilities
    from apps.makerspaces.closed_notice import save_notice

    def save():
        return save_notice(actor(), fresh(space), {'public_closed_notice': ''})

    def switched_off_after_admission():
        # Only the re-check under the row lock answers: the switch went off after the first read.
        with mock.patch.object(folded_capabilities, 'require_capability'):
            return save()

    first = gated(save, key)
    assert gated(switched_off_after_admission, key) == first
    return first


def _loan_policy(space, key):
    from apps.makerspaces.loan_policy_settings import update_loan_policy
    return gated(lambda: update_loan_policy(actor(), fresh(space), {}), key)


def _plan(space, key):
    from django.db import transaction
    from apps.inventory.equipment_plan_service import create_plan_locked

    def run():
        with transaction.atomic():
            create_plan_locked(makerspace=fresh(space), borrower=None, actor=actor(), kit_id=0, version_number=1)
    return gated(run, key)


def _kiosk_managed(space, key):
    from apps.makerspaces.station_views_admin import _managed_makerspace
    return gated(lambda: _managed_makerspace(actor(), space.pk), key)


def _kiosk_create(space, key):
    from apps.makerspaces.kiosk_station_services import KIOSK_KINDS, create_station
    return gated(lambda: create_station(fresh(space), actor=actor(), name='d13-station', kind=KIOSK_KINDS[0]), key)


def _consumables_space(space, key):
    from apps.inventory.views_consumables import _space
    return gated(lambda: _space(actor(), space.pk), key)


def _seed_kit_staff(space):
    from tests.census.r17_support_census_D13 import made_staff
    made_staff(space, 'machine_manager')  # staff standing without EDIT_INVENTORY: its 403 path runs the `before=` hook


def _kit_maker(space, key):
    from apps.accounts import rbac
    from apps.inventory.equipment_kit_views import _maker
    # `_maker` reads the switch twice: the `before=` hook only the 403 path runs (733) and the `require_module` the manager passes.
    answers = {gated(lambda: _maker(request_of(), space.pk, rbac.Action.EDIT_INVENTORY), key),
               gated(lambda: _maker(SimpleNamespace(user=space._d13_staff), space.pk, rbac.Action.EDIT_INVENTORY), key)}
    return answers.pop() if len(answers) == 1 else 'mixed'


def _shortages(space, key):
    return http_gated(space, key, 'get', 'admin-consumable-planned-shortages', (space.pk,))


def _warranty_vendor(space, key):
    from apps.warranty.services import _vendor
    return gated(lambda: _vendor(space.pk, 1), key)


def _vendor_create(space, key):
    from apps.procurement.services_vendors import create_vendor
    return gated(lambda: create_vendor(actor(), fresh(space), {}), key)


def _vendor_update(space, key):
    from apps.procurement.services_vendors import update_vendor
    return gated(lambda: update_vendor(actor(), SimpleNamespace(makerspace_id=space.pk, pk=0), {}), key)


def _vendor_space(space, key):
    from apps.procurement.views_vendors import _vendor_space
    return gated(lambda: _vendor_space(request_of(), space.pk), key)


def _pack_export(space, key):
    from apps.makerspaces.space_pack_export import export_pack
    return gated(lambda: export_pack(actor(), fresh(space)), key)


def _pack_preview(space, key):
    from apps.makerspaces.space_pack_services import preview_pack
    return gated(lambda: preview_pack(actor(), fresh(space), b''), key)


def _pack_apply(space, key):
    from django.db import transaction
    from apps.makerspaces.space_pack_services import _apply_pack_locked

    def run():
        with transaction.atomic():
            _apply_pack_locked(actor(), fresh(space), b'', base_checksum=None, creating=False)
    return gated(run, key)


def _donation_member_space(space, key):
    from apps.payments.donations.views_member import member_space
    return gated(lambda: member_space(actor(), space.pk, feat(key)), key)


def _subject_makerspace(space, key):
    from types import SimpleNamespace
    from apps.data_export.subject_views import SubjectExportBaseView
    from tests.census.r18_support_census_D13 import member_row
    view = SubjectExportBaseView()
    view.kwargs = {}
    request = SimpleNamespace(user=member_row(space).user)  # the view answers only a person who was a member here
    return gated(lambda: view.makerspace(request, space.pk), key)


def _subject_create(space, key):
    from apps.data_export.subject_services import create_subject_export
    return gated(lambda: create_subject_export(actor(), fresh(space)), key)


def _authorized_event(space, key):
    from apps.events.booking_decision_access import authorized_event
    from apps.events.models import Event
    event = Event.objects.get(makerspace=space)
    return gated(lambda: authorized_event(actor(), fresh(space), event.pk), key)


def _authorized_booking(space, key):
    from apps.events.booking_decision_access import authorized_booking
    return gated(lambda: authorized_booking(actor(), fresh(space), 1), key)


def _room_choices(space, key):
    return http_gated(space, key, 'get', 'admin-event-room-choices', (space.pk,))


def _broadcast(space, key):
    from apps.notifications.broadcasts import send_broadcast
    return gated(lambda: send_broadcast(fresh(space), actor=actor(), title='d13', body='d13'), key)


def _adapter_kiosk(space, key):
    from apps.devices.services_adapter_kiosk import _space
    return gated(lambda: _space(space.pk), key)


def _direct_loan(space, key):
    return http_gated(space, key, 'post', 'hardware_requests:direct-loans', (space.pk,))


def _booking_admission(space, key):
    from apps.bookings.admission import require_feature
    return gated(lambda: require_feature(SimpleNamespace(makerspace=fresh(space)), feat(key)), key)


def _discount_switches(space, key):
    from apps.payments.views_pricing_discounts import _switches
    return raised(lambda: _switches(fresh(space)))


def _photo_cutout(space, key):
    from apps.card_designs.views_image_adapter import _space
    return raised(lambda: _space(actor(), space.pk))


def _title_cards(space, key):
    from apps.card_designs.views_title_cards import _space
    return raised(lambda: _space(request_of(), space.pk))


def _repair_messaging(space, key):
    from apps.maintenance.repairs.channels import _messaging
    return _messaging(fresh(space), SimpleNamespace(phone='+15550100'), key, 'text', 'd13-ref').failure_code


def _repair_messaging_expect(key, on):
    return f'{key}_unconfigured' if on else f'{key}_off'


APPS = 'apps/'
CASES = {
    'slack_configuration': space_case(APPS + 'integrations/notification_slack_views.py', 'configuration',
                                      ('notifications',), _slack, modules=('slack',)),
    'closed_notice': space_case(APPS + 'makerspaces/closed_notice.py', 'save_notice',
                                ('feature:public_site.closed_notice',), _closed_notice,
                                features=('public_site.closed_notice',)),
    'loan_policy': space_case(APPS + 'makerspaces/loan_policy_settings.py', 'update_loan_policy',
                              ('request_workflow',), _loan_policy),
    'equipment_plan': space_case(APPS + 'inventory/equipment_plan_service.py', 'create_plan_locked',
                                 ('feature:inventory.consumables',), _plan, features=('inventory.consumables',)),
    'kiosk_managed': space_case(APPS + 'makerspaces/station_views_admin.py', '_managed_makerspace',
                                ('feature:inventory.kiosk',), _kiosk_managed, features=('inventory.kiosk',)),
    'kiosk_create': space_case(APPS + 'makerspaces/kiosk_station_services.py', 'create_station',
                               ('feature:inventory.kiosk',), _kiosk_create, features=('inventory.kiosk',)),
    'consumables_space': space_case(APPS + 'inventory/views_consumables.py', '_space', ('staff_admin',),
                                    _consumables_space, features=('inventory.consumables',)),
    'kit_maker': space_case(APPS + 'inventory/equipment_kit_views.py', '_maker', ('staff_admin',), _kit_maker,
                            seed=_seed_kit_staff),
    'planned_shortages': space_case(APPS + 'operations/views_consumable_shortages.py', 'PlannedShortageListView.get',
                                    ('staff_admin',), _shortages),
    'warranty_vendor': space_case(APPS + 'warranty/services.py', '_vendor', ('feature:inventory.vendors',),
                                  _warranty_vendor, features=('inventory.vendors',)),
    'vendor_create': space_case(APPS + 'procurement/services_vendors.py', 'create_vendor',
                                ('feature:inventory.vendors',), _vendor_create, features=('inventory.vendors',)),
    'vendor_update': space_case(APPS + 'procurement/services_vendors.py', 'update_vendor',
                                ('feature:inventory.vendors',), _vendor_update, features=('inventory.vendors',)),
    'vendor_space': space_case(APPS + 'procurement/views_vendors.py', '_vendor_space',
                               ('feature:inventory.vendors',), _vendor_space, features=('inventory.vendors',)),
    'pack_export': space_case(APPS + 'makerspaces/space_pack_export.py', 'export_pack', ('feature:packs.import',),
                              _pack_export, features=('packs.import',)),
    'pack_preview': space_case(APPS + 'makerspaces/space_pack_services.py', 'preview_pack',
                               ('feature:packs.import',), _pack_preview, features=('packs.import',)),
    'pack_apply': space_case(APPS + 'makerspaces/space_pack_services.py', '_apply_pack_locked',
                             ('feature:packs.import',), _pack_apply, features=('packs.import',)),
    'donation_member_space': space_case(APPS + 'payments/donations/views_member.py', 'member_space',
                                        ('feature:finance.donations', 'feature:finance.recurring_donations'),
                                        _donation_member_space,
                                        features=('finance.donations', 'finance.recurring_donations')),
    'subject_makerspace': space_case(APPS + 'data_export/subject_views.py', 'SubjectExportBaseView.makerspace',
                                     ('membership', 'feature:membership.self_export'),
                                     _subject_makerspace, modules=('membership', 'member_accounts'), seed=seed_member,
                                     features=('membership.self_export',)),
    # fb1d07de0 (persona-fx-setup F7): create, run and download share require_subject_access, which reads both switches.
    'subject_create': space_case(APPS + 'data_export/subject_services.py', 'require_subject_access',
                                 ('feature:membership.self_export',), _subject_create,
                                 modules=('membership', 'member_accounts'), features=('membership.self_export',)),
    'decision_event': space_case(APPS + 'events/booking_decision_access.py', 'authorized_event', ('bookings',),
                                 _authorized_event, modules=('events',), seed=seed_event),
    'decision_booking': space_case(APPS + 'events/booking_decision_access.py', 'authorized_booking', ('bookings',),
                                   _authorized_booking, modules=('events',)),
    'room_choices': space_case(APPS + 'events/views_room_choices.py', 'EventRoomChoicesView.get', ('bookings',),
                               _room_choices, modules=('events',)),
    'send_broadcast': space_case(APPS + 'notifications/broadcasts.py', 'send_broadcast',
                                 ('membership', 'feature:membership.broadcasts'), _broadcast,
                                 modules=('membership', 'notifications'), features=('membership.broadcasts',)),
    'adapter_kiosk_space': space_case(APPS + 'devices/services_adapter_kiosk.py', '_space',
                                      ('feature:inventory.self_checkout',), _adapter_kiosk,
                                      features=('inventory.self_checkout',)),
    'direct_loan_issue': space_case(APPS + 'hardware_requests/direct_loan_views.py', 'DirectLoanListCreateView.post',
                                    ('feature:inventory.self_checkout',), _direct_loan,
                                    features=('inventory.self_checkout',)),
    'booking_admission': space_case(APPS + 'bookings/admission.py', 'require_feature',
                                    ('feature:machines.time_booking',), _booking_admission,
                                    modules=('machines', 'bookings'), features=('machines.time_booking',)),
    'discount_switches': D((APPS + 'payments/views_pricing_discounts.py', '_switches'),
                           ('feature:charges.discounts',), _discount_switches, ok_or('PricingDisabled'),
                           features=('charges.discounts',)),
    'photo_cutout': D((APPS + 'card_designs/views_image_adapter.py', '_space'), ('feature:cards.photo_cutout',),
                      _photo_cutout, ok_or('SurfaceOff'), features=('cards.photo_cutout',)),
    'title_cards': D((APPS + 'card_designs/views_title_cards.py', '_space'), ('feature:membership.card_numbering',),
                     _title_cards, ok_or('NotFound'), modules=('membership',),
                     features=('membership.card_numbering',)),
    'repair_messaging': D((APPS + 'maintenance/repairs/channels.py', '_messaging'), ('sms', 'whatsapp'),
                          _repair_messaging, _repair_messaging_expect),
}

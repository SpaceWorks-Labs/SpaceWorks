"""Round 14: tenant-scoped projections and guards that read one module/capability, run directly over the real function."""
from types import SimpleNamespace

from tests.census.r14_support_census_D13 import (
    D, feat, fresh, none_or_zero, ok_or_refused, refusal, truthy,
)

AREA_MODULES = ('bookings', 'events', 'machines', 'membership')
FAMILY = {'events': 'events', 'bookings': 'bookings', 'machines': 'machines', 'public_inventory': 'inventory'}


def _grafana_areas(space, key):
    from apps.analytics.grafana_bundle import MODULE, areas
    return tuple(area for area in areas(SimpleNamespace(platform=False, makerspace=fresh(space))) if MODULE[area] == key)


def _grafana_expect(key, on):
    from apps.analytics.grafana_bundle import AREAS, MODULE
    owned = tuple(area for area in AREAS if MODULE[area] == key)
    assert owned, (key, 'no dashboard area is gated by this module')
    return owned if on else ()


def _repair_area_on(space, key):
    from apps.maintenance.repairs.areas import on
    return on(fresh(space), feat(key))


def _legacy_allowed(space, key):
    from apps.makerspaces.telemetry_public import legacy_allowed
    return legacy_allowed(fresh(space))


def _functional_links(space, key):
    from apps.makerspaces.public_page_projection import functional_links
    return FAMILY[key] in {link['family'] for link in functional_links(fresh(space))['links']}


def _public_catalogue(space, key):
    from apps.makerspaces.public_site import require_public_catalogue
    return refusal(lambda: require_public_catalogue(fresh(space)))


def _effective_policy(space, key):
    from apps.makerspaces.request_access import effective_policy
    return effective_policy(fresh(space))


def _effective_expect(key, on):
    from apps.makerspaces.request_access import ACCOUNTS, CONTACT
    return ACCOUNTS if on else CONTACT


def _workspace_events(space, key):
    from apps.organizations.workspace_payload import _events
    from apps.organizations.models import Organization
    result = _events(fresh(space), Organization())  # the switch decides before the organization is read
    return None if result is None else len(result)


def _workspace_rooms(space, key):
    from apps.organizations.workspace_payload import _rooms
    result = _rooms(fresh(space))
    return None if result is None else len(result)


def _induction(space, key):
    from apps.machines.induction import require_induction
    return refusal(lambda: require_induction(fresh(space)))


def _event_use_services(space, key):
    from apps.machines.event_use import _services
    return _services(fresh(space)) is not None


def _machines_now(space, key):
    from apps.presence.public_feed import machines_now
    return machines_now(fresh(space)) is not None


def _calendar_events(space, key):
    from apps.presence.public_feed import calendar_events
    return calendar_events(fresh(space)) is not None


def _display_event_title(space, key):
    from apps.presence.display import _event_title
    event = SimpleNamespace(makerspace_id=space.pk, is_public=True, status='published', title='D13 display event')
    registration = SimpleNamespace(event=event, member_id=7, status='attended')
    row = SimpleNamespace(event_registration=registration, status='attending_event', account_id=7)
    return _event_title(row, fresh(space))


def _event_is_public(space, key):
    from apps.makerspaces.account_profile_activity import event_is_public
    event = SimpleNamespace(is_public=True, listing='listed', page_state='live', status='published',
                            makerspace=fresh(space))
    return event_is_public(event)


def _pickup_needs_staff(space, key):
    from datetime import timedelta

    from django.utils import timezone

    from apps.shop.models import ShopOrder
    from apps.shop.pickup_status import pickup_requires_staff_confirmation
    event = SimpleNamespace(makerspace_id=space.pk, status='published', ends_at=timezone.now() + timedelta(days=1),
                            Status=SimpleNamespace(PUBLISHED='published'))
    order = SimpleNamespace(pickup_at=ShopOrder.Pickup.EVENT, status=ShopOrder.OPEN_STATUSES[0], pickup_event=event,
                            makerspace_id=space.pk, makerspace=fresh(space))
    return pickup_requires_staff_confirmation(order)


def _offers_shop(space, key):
    from apps.inventory.public_offers import _shop
    return bool(_shop(fresh(space)))


def _offers_machines(space, key):
    from apps.inventory.public_offers import _machines
    return bool(_machines(fresh(space)))


def _seed_room(space):
    from apps.bookings.models import BookableSpace
    BookableSpace.objects.create(makerspace=space, name='D13 public room', is_public=True)


def _offers_bookings(space, key):
    from apps.inventory.public_offers import build_public_offers
    return 'bookings' in build_public_offers([fresh(space)])[0][space.pk]


def _area_spaces(space, key):
    from apps.operations.reports_j_common import area_spaces
    return bool(area_spaces(space.pk, key))


def _community_enabled(space, key):
    from apps.makerspaces.reports_community import build_community_engagement
    rows = [row for row in build_community_engagement(fresh(space).pk).records if row['module_key'] == key]
    assert len(rows) == 1, (key, rows)
    return rows[0]['enabled']


def _reimbursement_module(space, key):
    from apps.events.reimbursement_gate import require_reimbursement_module
    return refusal(lambda: require_reimbursement_module(fresh(space)))


def _seed_member(space):
    from tests.return_helpers import make_member
    make_member('d13-r14-event-member', space, membership_role='member', role='requester')


def _event_membership(space, key):
    from apps.accounts.models import User
    from apps.events.registration_access import has_active_event_membership
    return has_active_event_membership(User.objects.get(username='d13-r14-event-member'), fresh(space))


def _event_offers(space, key):
    from apps.shop.event_offers import require_offers
    return refusal(lambda: require_offers(fresh(space)))


def _self_renewal(space, key):
    from apps.hardware_requests.renewal_workflow import self_renewal_allowed
    return bool(self_renewal_allowed(fresh(space), SimpleNamespace(account_self_renewal=key == 'member_accounts')))


def _booking_report_features(space, key):
    from apps.bookings.report_features import features_for_resource
    from tests.census.usage_world_census_D13 import actor
    return features_for_resource(actor(), SimpleNamespace(makerspace=fresh(space)), (True, {'manage_reservations'}), {})


def _ticket_flags(space, key):
    from apps.events.serializers_ticketing_public import EventTicketingPublicSerializer
    obj = SimpleNamespace(makerspace_id=space.pk, makerspace=fresh(space))
    return EventTicketingPublicSerializer()._feature_flags(obj)['membership']


def _broadcasts(space, key):
    from apps.notifications.views_broadcasts import require_broadcasts
    return refusal(lambda: require_broadcasts(fresh(space)))


def _public_intake(space, key):
    from apps.machines.public_intake_access import require_public_intake_available
    return refusal(lambda: require_public_intake_available(fresh(space)))


def _event_report_switch(space, key):
    from apps.events.report_switches import describe
    from tests.census.usage_world_census_D13 import actor
    rows = [row for row in describe(actor(), fresh(space))['switches'] if row['key'] == feat(key)]
    assert len(rows) == 1, (key, rows)
    return rows[0]['effective']


CASES = {
    'grafana_areas': D(('apps/analytics/grafana_bundle.py', 'areas'), AREA_MODULES, _grafana_areas, _grafana_expect),
    'repair_area_on': D(('apps/maintenance/repairs/areas.py', 'on'),
                        ('feature:inventory.tobuy', 'feature:machines.tobuy'), _repair_area_on, truthy),
    'legacy_telemetry': D(('apps/makerspaces/telemetry_public.py', 'legacy_allowed'), ('analytics',), _legacy_allowed,
                          truthy),
    'functional_links': D(('apps/makerspaces/public_page_projection.py', 'functional_links'),
                          ('bookings', 'events', 'machines', 'public_inventory'), _functional_links, truthy),
    'public_catalogue': D(('apps/makerspaces/public_site.py', 'require_public_catalogue'), ('public_inventory',),
                          _public_catalogue, ok_or_refused),
    'request_policy': D(('apps/makerspaces/request_access.py', 'effective_policy'), ('member_accounts',),
                        _effective_policy, _effective_expect),
    'workspace_events': D(('apps/organizations/workspace_payload.py', '_events'), ('events',), _workspace_events,
                          none_or_zero),
    'workspace_rooms': D(('apps/organizations/workspace_payload.py', '_rooms'), ('bookings',), _workspace_rooms,
                         none_or_zero),
    'induction': D(('apps/machines/induction.py', 'require_induction'), ('events',), _induction, ok_or_refused,
                   modules=('machines',), features=('machines.induction_events',)),
    'event_use_services': D(('apps/machines/event_use.py', '_services'), ('events',), _event_use_services, truthy),
    'machines_now': D(('apps/presence/public_feed.py', 'machines_now'), ('machines',), _machines_now, truthy),
    'calendar_events': D(('apps/presence/public_feed.py', 'calendar_events'), ('events',), _calendar_events, truthy),
    'display_event_title': D(('apps/presence/display.py', '_event_title'), ('events',), _display_event_title,
                             lambda key, on: 'D13 display event' if on else None),
    'event_is_public': D(('apps/makerspaces/account_profile_activity.py', 'event_is_public'), ('events',),
                         _event_is_public, truthy),
    'pickup_needs_staff': D(('apps/shop/pickup_status.py', 'pickup_requires_staff_confirmation'), ('events',),
                            _pickup_needs_staff, lambda key, on: not on, modules=('shop',)),
    'offers_shop': D(('apps/inventory/public_offers.py', '_shop'), ('shop', 'feature:shop.online'), _offers_shop,
                     truthy, features=('shop.online',)),
    'offers_machines': D(('apps/inventory/public_offers.py', '_machines'),
                         ('machine_service', 'machines', 'feature:machines.job_requests', 'membership', 'presence'),
                         _offers_machines, truthy, modules=('machines', 'machine_service', 'membership', 'presence'),
                         features=('machines.job_requests',)),
    'offers_bookings': D(('apps/inventory/public_offers.py', 'build_public_offers'), ('bookings',), _offers_bookings,
                         truthy, seed=_seed_room),
    'area_spaces': D(('apps/operations/reports_j_common.py', 'area_spaces'),
                     ('devices', 'events', 'machines', 'membership'), _area_spaces, truthy),
    'community_engagement': D(('apps/makerspaces/reports_community.py', 'build_community_engagement'),
                              ('member_accounts', 'mobile'), _community_enabled, truthy),
    'reimbursement_module': D(('apps/events/reimbursement_gate.py', 'require_reimbursement_module'),
                              ('event_reimbursements',), _reimbursement_module, ok_or_refused),
    'event_membership': D(('apps/events/registration_access.py', 'has_active_event_membership'), ('membership',),
                          _event_membership, truthy, seed=_seed_member),
    'event_offers': D(('apps/shop/event_offers.py', 'require_offers'), ('events',), _event_offers, ok_or_refused,
                      modules=('shop',), features=('shop.event_pickup',)),
    'self_renewal': D(('apps/hardware_requests/renewal_workflow.py', 'self_renewal_allowed'),
                      ('membership', 'member_accounts'), _self_renewal, truthy),
    'booking_report_features': D(('apps/bookings/report_features.py', 'features_for_resource'), ('reports',),
                                 _booking_report_features, lambda key, on: ['analytics'] if on else [],
                                 modules=('bookings',), features=('bookings.analytics',)),
    'ticket_flags': D(('apps/events/serializers_ticketing_public.py',
                       'EventTicketingPublicSerializer._feature_flags'), ('membership',), _ticket_flags, truthy),
    'broadcasts': D(('apps/notifications/views_broadcasts.py', 'require_broadcasts'),
                    ('membership', 'feature:membership.broadcasts'), _broadcasts, ok_or_refused,
                    modules=('membership', 'notifications'), features=('membership.broadcasts',)),
    'public_intake': D(('apps/machines/public_intake_access.py', 'require_public_intake_available'),
                       ('membership', 'presence'), _public_intake, ok_or_refused,
                       modules=('machines', 'machine_service', 'membership', 'presence'),
                       features=('machines.job_requests',)),
    'event_report_switches': D(('apps/events/report_switches.py', 'describe'),
                               ('feature:reports.event_exports', 'feature:reports.event_pdf'), _event_report_switch,
                               truthy, modules=('events', 'reports')),
}

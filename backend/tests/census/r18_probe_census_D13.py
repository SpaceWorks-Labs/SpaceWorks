"""Round 18 (part b): readers observed by the SQL they run or the branch they take.

For an empty tenant the switch-on answer of these readers equals the switch-off answer (an empty list, None, False), so
the case observes what differs: the table the on-phase body queries (`queried`), the identity guard a no-membership
person is refused by (`branch`), the section a payload carries (`payload_has`). Every expectation is the reader's
contract: the switch decides whether that body runs at all.
"""
from tests.census.r18_support_census_D13 import (
    APPS, actor, branch, event_row, fresh, gated, http_gated, made_event, member_row, ns, payload_has, queried,
    raised_or_ok, seed_member, seed_person, space_case, touched, value_case,
)
from tests.census.r15_support_census_D13 import expected_answer

LIMITS = 'apps.managed_hosting.limit_notices'
LINK_LOG = 'apps.bookings.event_link_notices'
DECISION = ('apps.events.models_booking_decision', 'EventBookingDecision')
MEMBERSHIP = ('apps.makerspaces.models', 'MakerspaceMembership')


def _table(spec):
    import importlib
    return getattr(importlib.import_module(spec[0]), spec[1])._meta.db_table


def _title_reissue(space, key):
    from apps.card_designs.title_reissue import after_title_change
    membership = member_row(space)
    return queried(lambda: after_title_change(actor(), membership, ns(pk=-1)),
                   _table(('apps.makerspaces.models', 'MemberCard')))


def _organisations(space, key):
    from apps.card_designs.views_approval import organisations_for
    return queried(lambda: list(organisations_for(fresh(space))),
                   _table(('apps.events.organizer_models', 'EventOrganizer')))


def _stand_in_booking(space):
    return ns(space=ns(makerspace=fresh(space), name='d13'), pk=0, calendar_sequence=0)


def _booking_changed(space, key):
    from apps.bookings.event_link_notices import booking_changed
    booking = _stand_in_booking(space)
    return touched(lambda: booking_changed(booking, 'moved'), _table(DECISION), LINK_LOG)


def _room_out(space, key):
    from apps.bookings.event_link_notices import room_out_of_service
    booking = _stand_in_booking(space)
    return touched(lambda: room_out_of_service(booking, ns(started_at=None, pk=0)), _table(DECISION), LINK_LOG)


def _venue(space, key):
    import uuid
    from apps.bookings.views_venue import PublicEventVenueView
    return gated(lambda: PublicEventVenueView().get(ns(user=actor()), space.slug, uuid.uuid4()), key)


def _room_step(space, key):
    from apps.events.venue_step import run_room_step
    try:
        result = run_room_step(actor(), fresh(space), event_row(space), {'mode': 'link', 'booking_id': 0})
    except Exception as exc:  # noqa: BLE001 - the on-phase link step failed past the switch
        expected_answer(exc)
        return 'reached'
    return 'refused' if isinstance(result, dict) and result.get('code') == 'module_disabled' else 'reached'


def _bulk_invites(space, key):
    from django.db import transaction
    from apps.events.services_bulk_invites import bulk_invites

    def run():
        with transaction.atomic():
            bulk_invites(event_row(space), actor(), ['d13-r18@example.test'])
    return gated(run, key)


def _payout_bridge(space, key):
    from apps.events.attendance_payout_bridge import publish_payout_eligibility_locked
    return queried(lambda: publish_payout_eligibility_locked(event=event_row(space), registration=None, actor=actor()),
                   _table(('apps.event_reimbursements.models', 'ReimbursementProgramme')))


def _kit_maker(space, key):
    from apps.inventory.equipment_public_kit_views import _maker
    return branch(lambda: _maker(ns(user=space._d13_person), space.slug))


def _waitlist_member(space, key):
    from apps.hardware_requests.waitlist import require_waitlist_member
    return branch(lambda: require_waitlist_member(space._d13_person, fresh(space)))


def _telemetry(space, key):
    from django.apps import apps
    from apps.makerspaces.telemetry_public import effective_telemetry
    table = apps.get_model('analytics', 'AnalyticsConnection')._meta.db_table
    return queried(lambda: effective_telemetry(fresh(space)), table)


def _notify_reached(space, key):
    from apps.managed_hosting.limit_notices import notify_reached
    return touched(lambda: notify_reached(fresh(space), 'events', '2026-11', 'events'), _table(MEMBERSHIP), LIMITS)


def _notify_threshold(space, key):
    from apps.managed_hosting.limit_notices import notify_threshold
    return touched(lambda: notify_threshold(fresh(space), 'events', 'events', 80, 80, '2026-11'), _table(MEMBERSHIP),
                   LIMITS)


def _funnel(space, key):
    from apps.makerspaces.join_funnel import funnel_counts
    return queried(lambda: funnel_counts(fresh(space)), _table(('apps.events.models', 'EventRegistration')))


def _activity(*sections):
    def call(space, key):
        from apps.makerspaces.member_activity_service import member_activity
        return payload_has(lambda: member_activity(member_row(space)), *sections)
    return call


def _missing_bills(space, key):
    from apps.payments.bill_sweeper import issue_missing_bills
    return queried(lambda: issue_missing_bills(makerspace_id=space.pk), _table(('apps.payments.models', 'Payment')))


def _plan_sac(space, key):
    from apps.payments.models import Payment
    from apps.payments.tax.plan_sac import with_plan_sac
    snapshot = {'mode': 'gst_india', 'sac_code': '999599'}
    return queried(lambda: with_plan_sac(fresh(space), Payment.SubjectType.MEMBERSHIP_TERM, 0, snapshot),
                   _table(('apps.makerspaces.models', 'MembershipTerm')))


def _shortages(spec):
    def call(space, key):
        from apps.operations.consumable_shortages import planned_shortages
        return queried(lambda: planned_shortages(actor(), fresh(space)), _table(spec))
    return call


def _shop_hits(space, key):
    from apps.admin_api.search_sources_more import extra_hits
    return queried(lambda: extra_hits(actor(), fresh(space), 'zz', 5), _table(('apps.shop.models', 'ShopOrder')))


def _member_filters(space, key):
    from apps.admin_api.member_register_filters import apply_member_filters
    from apps.makerspaces.models import MakerspaceMembership
    return queried(lambda: apply_member_filters(MakerspaceMembership.objects.all(), {'unit': '1'}, fresh(space)),
                   _table(('apps.makerspaces.models_member_units', 'MemberUnit')))


def _kit_preview(space, key):
    route = 'hardware_requests:staff-kit-preview'
    issue = http_gated(space, key, 'post', route, (space.pk,), {'phase': 'issue', 'container_id': 1})
    if key == 'feature:inventory.self_checkout':
        returned = http_gated(space, key, 'post', route, (space.pk,), {
            'phase': 'return', 'loan_id': space._d13_r25d_loan.pk,
        })
        assert returned == issue
    return issue


def seed_returned_direct_loan(space):
    from tests.census.r25_d_pending_census_D13 import seed_direct_loan

    seed_direct_loan(space)


def seed_event_only(space):
    made_event(space)


TITLE = ('feature:membership.title_card_reissue', 'membership')
CASES = {
    'r18_title_reissue': space_case(APPS + 'card_designs/title_reissue.py', 'after_title_change', TITLE,
                                    _title_reissue, modules=('membership',), features=('membership.title_card_reissue',),
                                    seed=seed_member),
    'r18_organisations': space_case(APPS + 'card_designs/views_approval.py', 'organisations_for', ('events',),
                                    _organisations),
    'r18_booking_changed': space_case(APPS + 'bookings/event_link_notices.py', 'booking_changed', ('events',),
                                      _booking_changed, modules=('bookings',)),
    'r18_room_out': space_case(APPS + 'bookings/event_link_notices.py', 'room_out_of_service', ('events',), _room_out,
                               modules=('bookings',), features=('bookings.room_maintenance',)),
    'r18_venue': space_case(APPS + 'bookings/views_venue.py', 'PublicEventVenueView.get', ('events',), _venue),
    'r18_room_step': space_case(APPS + 'events/venue_step.py', 'run_room_step', ('bookings',), _room_step,
                                modules=('events',), seed=seed_event_only),
    'r18_bulk_invites': space_case(APPS + 'events/services_bulk_invites.py', 'bulk_invites', ('email',), _bulk_invites,
                                   modules=('events',), seed=seed_event_only),
    'r18_payout_bridge': space_case(APPS + 'events/attendance_payout_bridge.py', 'publish_payout_eligibility_locked',
                                    ('event_reimbursements',), _payout_bridge, modules=('events',),
                                    seed=seed_event_only),
    'r18_kit_maker': value_case(APPS + 'inventory/equipment_public_kit_views.py', '_maker', ('membership',), _kit_maker,
                                raised_or_ok, modules=('public_inventory',), seed=seed_person),
    'r18_waitlist_member': value_case(APPS + 'hardware_requests/waitlist.py', 'require_waitlist_member',
                                      ('membership',), _waitlist_member, raised_or_ok, seed=seed_person),
    'r18_telemetry': space_case(APPS + 'makerspaces/telemetry_public.py', 'effective_telemetry', ('analytics',),
                                _telemetry),
    'r18_notify_reached': space_case(APPS + 'managed_hosting/limit_notices.py', 'notify_reached', ('notifications',),
                                     _notify_reached),
    'r18_notify_threshold': space_case(APPS + 'managed_hosting/limit_notices.py', 'notify_threshold',
                                       ('notifications',), _notify_threshold),
    'r18_funnel': space_case(APPS + 'makerspaces/join_funnel.py', 'funnel_counts', ('events',), _funnel),
    'r18_activity_service': space_case(APPS + 'makerspaces/member_activity_service.py', 'member_activity',
                                       ('machine_service',), _activity('print_requests'), modules=('membership',),
                                       seed=seed_member),
    'r18_activity_bookings': space_case(APPS + 'makerspaces/member_activity_service.py', 'member_activity',
                                        ('bookings',), _activity('bookings', 'included_hours'), modules=('membership',),
                                        seed=seed_member),
    'r18_activity_events': space_case(APPS + 'makerspaces/member_activity_service.py', 'member_activity', ('events',),
                                      _activity('event_registrations'), modules=('membership',), seed=seed_member),
    'r18_missing_bills': space_case(APPS + 'payments/bill_sweeper.py', 'issue_missing_bills',
                                    ('feature:billing.documents',), _missing_bills, features=('billing.documents',)),
    'r18_plan_sac_tax': space_case(APPS + 'payments/tax/plan_sac.py', 'with_plan_sac', ('feature:billing.plan_sac',),
                                   _plan_sac, features=('billing.plan_sac',)),
    'r18_shortages_events': space_case(APPS + 'operations/consumable_shortages.py', 'planned_shortages', ('events',),
                                       _shortages(('apps.events.models', 'Event')), features=('inventory.consumables',)),
    'r18_shortages_bookings': space_case(APPS + 'operations/consumable_shortages.py', 'planned_shortages',
                                         ('bookings',), _shortages(('apps.bookings.models', 'Booking')),
                                         features=('inventory.consumables',)),
    'r18_shop_hits': space_case(APPS + 'admin_api/search_sources_more.py', 'extra_hits', ('shop',), _shop_hits),
    'r18_member_filters': space_case(APPS + 'admin_api/member_register_filters.py', 'apply_member_filters',
                                     ('feature:membership.units', 'membership'), _member_filters,
                                     modules=('membership',), features=('membership.units',)),
    'r18_kit_preview_loans': space_case(APPS + 'hardware_requests/kit_views.py', 'StaffKitPreviewView.post',
                                        ('feature:inventory.self_checkout',), _kit_preview,
                                        features=('inventory.self_checkout',), modules=('request_workflow',),
                                        seed=seed_returned_direct_loan),
    'r18_kit_preview_containers': space_case(APPS + 'hardware_requests/kit_views.py', 'StaffKitPreviewView.post',
                                             ('containers',), _kit_preview, features=('inventory.self_checkout',),
                                             modules=('request_workflow',)),
}

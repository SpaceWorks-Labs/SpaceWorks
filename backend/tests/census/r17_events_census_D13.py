"""Round 17 (part a): events / bookings / presence readers (value readers on stand-ins, seeded event / room gates)."""
from tests.census.r17_support_census_D13 import (
    APPS, actor, empty_list, fresh, gated, made_event, made_room, ns, quiet, request_of, sentinel, space_case,
    value_case,
)


def _live_event(space, key):
    from apps.accounts.services_event_grants import live_event
    return live_event(space._d13_event.pk) is not None


def _tentative(space, key):
    from datetime import datetime, timezone
    from apps.bookings.event_holds import tentative_booking_ids
    moment = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return empty_list(lambda: tentative_booking_ids(ns(makerspace=fresh(space)), moment, moment))


def _event_labels(space, key):
    from apps.bookings.event_labels import event_labels
    return sentinel(lambda: event_labels(actor(), fresh(space), [object()]), {})


def _events_section(space, key):
    from apps.inventory.public_stats_events import events_section
    return sentinel(lambda: events_section(fresh(space), object()), None)


def _public_events(space, key):
    from apps.makerspaces.public_profile_projection import public_events
    return empty_list(lambda: public_events(ns(show_events=True, membership=ns(makerspace=fresh(space)))))


def _scope_badges(space, key):
    from apps.makerspaces.profile_history_public import _scope_badges
    return quiet(lambda: _scope_badges(ns(membership=ns(makerspace=fresh(space))), {}))


def _included_hours(space, key):
    from apps.makerspaces.member_allowances import _included_hours
    return empty_list(lambda: _included_hours(fresh(space), object(), None))


def _presence_booking(space, key):
    from apps.presence.related import _booking
    return sentinel(lambda: _booking(actor(), fresh(space), ns(), None), None)


def _presence_event(space, key):
    from apps.presence.related import _event
    return sentinel(lambda: _event(actor(), fresh(space), ns(event_registration=ns())), None)


def _event_cards(space, key):
    from apps.makerspaces.public_page_derived import event_cards
    return sentinel(lambda: event_cards('makerspace', fresh(space), page=None), ([], 0))


def _check_out(space, key):
    from apps.machines.sessions_sweep import _check_out
    return sentinel(lambda: _check_out(ns(makerspace=fresh(space)), None), None)


def _maintenance_link(space, key):
    from apps.bookings.admission_readiness import _maintenance_link
    checks = [{'code': 'machine_repair', 'state': 'd13-blocked'}]
    return sentinel(lambda: _maintenance_link(actor(), ns(makerspace=fresh(space), pk=1), checks), None)


def _loan_due(space, key):
    from apps.events.calendar_feed_combined import _loan_due_components
    return empty_list(lambda: _loan_due_components(fresh(space), object()))


def _term_end(space, key):
    from apps.events.calendar_feed_combined import _term_end_components
    return empty_list(lambda: _term_end_components(fresh(space), object()))


def _calendar_maintenance(space, key):
    from apps.events.calendar_feed_combined import _maintenance
    return empty_list(lambda: _maintenance(fresh(space), object()))


def _feed_space(space, key):
    from apps.events.views_calendar_feeds_r2 import _space
    return gated(lambda: _space(space.pk, 'combined'), key)


def _staff_desk(space, key):
    from apps.events.equipment_desk import staff_desk
    return gated(lambda: staff_desk(actor(), space.pk, space._d13_event.pk), key)


def _planning_event(space, key):
    from apps.events.equipment_window import planning_event
    return gated(lambda: planning_event(actor(), space.pk, space._d13_event.pk), key)


def _event_picker(space, key):
    from apps.events.views_equipment_picker import EventEquipmentProductsView
    return gated(lambda: EventEquipmentProductsView().get(request_of(), space.pk, space._d13_event.pk), key)


def _booking_picker(space, key):
    from apps.bookings.views_equipment_picker import BookingEquipmentProductsView
    return gated(lambda: BookingEquipmentProductsView().get(request_of(), space.pk, space._d13_room.pk), key)


def _enabled(call):
    """`enabled` of the answer; an exception means the on-phase body ran past the switch against a bare request."""
    def run(space, key):
        try:
            return call(space).data['enabled']
        except Exception:  # noqa: BLE001 - raised after the switch was read
            return True
    return run


def _event_loans(space):
    from apps.events.views_event_loans_passes import EventLoansView
    return EventLoansView().get(request_of(), space._d13_event.pk)


def _event_passes(space):
    from apps.events.views_event_loans_passes import EventGuestPassesView
    return EventGuestPassesView().get(request_of(), space._d13_event.pk)


def _kit_param(index):
    def call(space, key):
        from apps.inventory.equipment_public_kits import eligible_versions
        return bool(eligible_versions(fresh(space)).query.annotations['_public_safe'].params[index])
    return call


def seed_geofence(space):
    from apps.makerspaces.models import Makerspace
    Makerspace.objects.filter(pk=space.pk).update(geofence_enabled=True, geofence_latitude=1, geofence_longitude=1,
                                                  geofence_radius_m=200)


def _evaluate_geofence(space, key):
    from apps.presence.geofence import evaluate_geofence
    return evaluate_geofence(fresh(space), latitude=1.0, longitude=1.0, accuracy=5.0) is not None


def _require_inside(space, key):
    from apps.presence.geofence import require_inside
    from apps.presence.policy import PresenceError
    try:
        require_inside(fresh(space), latitude=1.0, longitude=1.0, accuracy=5.0)
    except PresenceError:
        return 'refused'
    return 'reached'


CASES = {
    'r17_live_event': value_case(APPS + 'accounts/services_event_grants.py', 'live_event', ('events',), _live_event,
                                 seed=made_event),
    'r17_tentative_ids': space_case(APPS + 'bookings/event_holds.py', 'tentative_booking_ids', ('events',), _tentative),
    'r17_event_labels': space_case(APPS + 'bookings/event_labels.py', 'event_labels', ('events',), _event_labels),
    'r17_events_section': space_case(APPS + 'inventory/public_stats_events.py', 'events_section', ('events',),
                                     _events_section),
    'r17_public_events': space_case(APPS + 'makerspaces/public_profile_projection.py', 'public_events', ('events',),
                                    _public_events),
    'r17_scope_badges': space_case(APPS + 'makerspaces/profile_history_public.py', '_scope_badges', ('events',),
                                   _scope_badges),
    'r17_included_hours': space_case(APPS + 'makerspaces/member_allowances.py', '_included_hours', ('bookings',),
                                     _included_hours),
    'r17_presence_booking': space_case(APPS + 'presence/related.py', '_booking', ('bookings',), _presence_booking),
    'r17_presence_event': space_case(APPS + 'presence/related.py', '_event', ('events',), _presence_event),
    'r17_event_cards': space_case(APPS + 'makerspaces/public_page_derived.py', 'event_cards', ('events',), _event_cards),
    'r17_check_out': space_case(APPS + 'machines/sessions_sweep.py', '_check_out', ('presence',), _check_out),
    'r17_maintenance_link': space_case(APPS + 'bookings/admission_readiness.py', '_maintenance_link',
                                       ('feature:machines.maintenance',), _maintenance_link, modules=('machines',),
                                       features=('machines.maintenance',)),
    'r17_loan_due': space_case(APPS + 'events/calendar_feed_combined.py', '_loan_due_components', ('request_workflow',),
                               _loan_due),
    'r17_term_end': space_case(APPS + 'events/calendar_feed_combined.py', '_term_end_components', ('membership',),
                               _term_end),
    'r17_calendar_maintenance': space_case(APPS + 'events/calendar_feed_combined.py', '_maintenance',
                                           ('feature:machines.maintenance', 'feature:maintenance.calendar_feed'),
                                           _calendar_maintenance, modules=('machines', 'maintenance'),
                                           features=('machines.maintenance', 'maintenance.calendar_feed')),
    'r17_feed_space': space_case(APPS + 'events/views_calendar_feeds_r2.py', '_space',
                                 ('feature:calendar.combined_feed',), _feed_space, modules=('events',),
                                 features=('calendar.combined_feed',)),
    'r17_staff_desk': space_case(APPS + 'events/equipment_desk.py', 'staff_desk', ('request_workflow',), _staff_desk,
                                 modules=('events',), seed=made_event),
    'r17_planning_event': space_case(APPS + 'events/equipment_window.py', 'planning_event', ('request_workflow',),
                                     _planning_event, modules=('events',), seed=made_event),
    'r17_event_picker': space_case(APPS + 'events/views_equipment_picker.py', 'EventEquipmentProductsView.get',
                                   ('request_workflow',), _event_picker, modules=('events',), seed=made_event),
    'r17_booking_picker': space_case(APPS + 'bookings/views_equipment_picker.py', 'BookingEquipmentProductsView.get',
                                     ('request_workflow', 'feature:loans.enabled'), _booking_picker,
                                     modules=('bookings',), seed=made_room),
    'r17_event_loans': value_case(APPS + 'events/views_event_loans_passes.py', 'EventLoansView.get',
                                  ('feature:loans.enabled', 'request_workflow'), _enabled(_event_loans),
                                  modules=('events',), seed=made_event),
    'r17_event_passes': value_case(APPS + 'events/views_event_loans_passes.py', 'EventGuestPassesView.get',
                                   ('feature:membership.guest_passes',), _enabled(_event_passes), modules=('events',),
                                   features=('membership.guest_passes',), seed=made_event),
    'r17_kit_workflow': value_case(APPS + 'inventory/equipment_public_kits.py', 'eligible_versions',
                                   ('request_workflow', 'feature:loans.enabled'), _kit_param(1)),
    'r17_kit_consumables': value_case(APPS + 'inventory/equipment_public_kits.py', 'eligible_versions',
                                      ('feature:inventory.consumables',), _kit_param(2)),
    'r17_geofence_evaluate': value_case(APPS + 'presence/geofence.py', 'evaluate_geofence',
                                        ('feature:presence.geofence',), _evaluate_geofence, modules=('presence',),
                                        seed=seed_geofence),
    'r17_geofence_require': space_case(APPS + 'presence/geofence.py', 'require_inside', ('feature:presence.geofence',),
                                       _require_inside, modules=('presence',), seed=seed_geofence),
}

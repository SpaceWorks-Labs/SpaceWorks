"""Round 19 (decision 670, census D13 round 15): reader cases that replace stand-in observations from rounds 15-18.

Same contract as rounds 15-18 (the REAL reader runs for a `world` tenant on / off / restored through `reader_cycle`).
The deferred rounds-16/17 versions observed the answer of a reader whose switch-on branch ALSO answered "empty" for a
stand-in argument (`[]`, a ValidationError), so the on phase looked like the off phase. These cases observe the
reached branch itself: the SQL its on-phase body runs, or the exact refusal text only the switch-off line produces.
"""
from tests.census.r18_support_census_D13 import (
    APPS, actor, fresh, queried, seed_person, space_case,
)
from tests.census.r16_support_census_D13 import off_only, value_case


def _calendar_maintenance(space, key):
    from apps.events.calendar_feed_combined import _maintenance
    from apps.maintenance.models import MaintenanceSchedule
    return queried(lambda: _maintenance(fresh(space), actor()), MaintenanceSchedule._meta.db_table)


def _included_hours(space, key):
    from apps.makerspaces.member_allowances import _included_hours
    from apps.makerspaces.models_membership_terms import MembershipTerm
    return queried(lambda: _included_hours(fresh(space), space._d13_person, None), MembershipTerm._meta.db_table)


def _segment_members(space, key):
    from rest_framework.exceptions import ValidationError
    from apps.notifications.broadcasts import segment_members
    try:
        segment_members(fresh(space), {'machine_type_id': 1})
    except ValidationError as exc:
        return 'refused' if 'Machines are disabled.' in str(exc.detail) else 'reached'
    return 'reached'


def _loan_event(space, key):
    from apps.events.models_loan_context import EventLoanContext
    from apps.hardware_requests.loan_event_notice import loan_event
    from apps.hardware_requests.models import HardwareRequest
    return queried(lambda: loan_event(HardwareRequest(pk=1, makerspace=fresh(space))), EventLoanContext._meta.db_table)


def _sponsor_present(space, key):
    from apps.makerspaces.guest_pass_issue import _sponsor_present
    return _sponsor_present(space._d13_person, fresh(space))


CASES = {
    'r19_calendar_maintenance': space_case(
        APPS + 'events/calendar_feed_combined.py', '_maintenance',
        ('feature:machines.maintenance', 'feature:maintenance.calendar_feed'), _calendar_maintenance,
        modules=('machines', 'maintenance'), features=('machines.maintenance', 'maintenance.calendar_feed')),
    'r19_included_hours': space_case(
        APPS + 'makerspaces/member_allowances.py', '_included_hours', ('bookings',), _included_hours,
        modules=('bookings', 'membership'), seed=seed_person),
    'r19_segment_members': space_case(
        APPS + 'notifications/broadcasts.py', 'segment_members', ('machines',), _segment_members),
    'r19_loan_event': space_case(APPS + 'hardware_requests/loan_event_notice.py', 'loan_event', ('events',),
                                 _loan_event),
    'r19_sponsor_present': value_case(APPS + 'makerspaces/guest_pass_issue.py', '_sponsor_present', ('presence',),
                                      _sponsor_present, off_only, seed=seed_person),
}

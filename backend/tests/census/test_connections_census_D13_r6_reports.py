"""Round 6, held cell 266: events > reports.* readers (module + export/PDF capabilities) both ways.

The real `EventAdminSerializer.get_report_features` runs for a tenant manager (analytics, exports, PDF) and for an
event grantee holding manage_registrations (analytics + exports only, decision 248), while the module and each
capability are flipped through the audited writers.
"""
from types import SimpleNamespace

import pytest

from apps.events.models import Event
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.support_r6_census_D13 import settings_client
from tests.events.manual_grant_fixture import create_manual_grant
from tests.events.test_lane_d_report_projection_queries import ReportProjection, report_page
from tests.events.ticketing_helpers import account

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.area_reports]
READER = ('apps/events/serializers_event_details.py', 'EventAdminSerializer.get_report_features')
ON = {'manager': ['analytics', 'exports', 'pdf'], 'grantee': ['analytics', 'exports']}
OFF = {
    'reports': {'manager': [], 'grantee': []},
    'feature:reports.event_exports': {'manager': ['analytics', 'pdf'], 'grantee': ['analytics']},
    'feature:reports.event_pdf': {'manager': ['analytics', 'exports'], 'grantee': ['analytics', 'exports']},
}


@pytest.mark.parametrize('upstream', sorted(OFF))
def test_event_report_hints_read_each_reports_switch_both_ways(upstream):
    space, manager, events = report_page('tenant', audit=True)
    event = events[0]
    grantee = account('d13-report-grantee')
    create_manual_grant(makerspace=space, event=event, user=grantee, granted_by=manager,
                        permissions=['manage_registrations'])
    settings_client(space)

    def read():
        space.refresh_from_db()
        rows = {}
        for name, user in (('manager', manager), ('grantee', grantee)):
            # A fresh row and context per call: the serializer caches module checks per response only.
            fresh = Event.objects.get(pk=event.pk)
            rows[name] = ReportProjection(fresh, context={'request': SimpleNamespace(user=user)}).data['report_features']
        return rows

    reader_cycle(space, upstream, read, expected_on=ON, expected_off=OFF[upstream], readers={READER},
                 retained=(Event.objects.filter(pk=event.pk),))

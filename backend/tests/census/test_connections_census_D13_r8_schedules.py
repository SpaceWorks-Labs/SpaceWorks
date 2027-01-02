"""Report schedules read each report's capability switch at claim time and on run-now (round 8, group 2)."""
import pytest
from django.db import connection
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.operations.models_report_schedules import ReportSchedule
from apps.operations.report_registry import REPORT_REGISTRY
from tests.account_split.sweep_helpers import make_role_account
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.round8_readers_census_D13 import SCHEDULE_CLAIM, SCHEDULE_RUN_NOW, schedule_features, schedule_unowned
from tests.census.switches_census_D13 import world
from tests.modules.switch_matrix_object_helpers import client_for

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_reports]
FEATURES = schedule_features()


def _definition(feature):
    """A report carrying this capability, a schedulable one if any, written from the registry, not the reader."""
    carrying = (d for d in REPORT_REGISTRY.values() if d.required_feature == feature)
    return sorted(carrying, key=lambda d: (not d.schedulable, d.key))[0]


def _world(feature):
    definition = _definition(feature)
    parts = [part for source in definition.required_modules for part in source.split('|')]
    modules = {'reports'} | {part for part in parts if '.' not in part}
    features = {feature} | {part for part in parts if '.' in part}
    space = world('d13-schedule', modules, features=features)
    # A schedule runs only for its owner, and a report with names only for space staff (decision 2337).
    owner = make_role_account(space, role_slug="space_manager", username="d13-schedule-owner")
    space._schedule_owner = owner
    schedule = ReportSchedule.objects.create(
        makerspace=space, report_key=definition.key, next_run_at=timezone.now(), created_by=owner,
        format=definition.allowed_formats[0], cadence='weekly', is_active=True)
    return space, schedule


@pytest.mark.parametrize('feature', FEATURES)
def test_schedule_claim_reads_the_reports_capability_both_ways(feature):
    from apps.operations.report_schedule_services import _claim
    assert connection.get_autocommit()
    space, schedule = _world(feature)

    skips = AuditLog.objects.filter(makerspace=space, action='report_schedule.skipped').order_by('pk')

    def call():
        counts = {'delivered': 0, 'failed': 0, 'skipped': 0}
        before = set(skips.values_list('pk', flat=True))
        claimed = _claim(schedule.pk, timezone.now(), True, counts)
        reasons = [row.meta.get('reason') for row in skips.all() if row.pk not in before]
        return (claimed.pk if claimed else None, counts['skipped'], reasons)
    # Some capabilities carry only reports that cannot be scheduled: mailing them would pass their data on, so the
    # serializer refuses to create such a schedule, and a row written directly, as here, is skipped as
    # "report_unavailable". Releases 0.9.2 and 0.9.3 have none of those reports, so an update brings no such schedule.
    # With the switch off the capability stops the claim first, without an audit row.
    runs = (schedule.pk, 0, []) if _definition(feature).schedulable else (None, 1, ['report_unavailable'])
    reader_cycle(space, 'feature:' + feature, call, expected_on=runs, expected_off=(None, 1, []),
                 readers={SCHEDULE_CLAIM})


@pytest.mark.parametrize('feature', FEATURES)
def test_run_now_refuses_while_the_reports_capability_is_off(feature):
    assert connection.get_autocommit()
    space, schedule = _world(feature)
    client = client_for(space._schedule_owner, space, False)  # the platform root is not this space's staff

    def call():
        response = client.post(reverse('report-schedule-run-now', args=[schedule.pk]),
                               HTTP_X_MAKERSPACE_ID=str(space.pk))
        body = response.json() if response.content else {}
        refused = response.status_code == 404 and body.get('code') == 'feature_disabled' and body.get('feature') == feature
        return 'refused' if refused else 'served'
    reader_cycle(space, 'feature:' + feature, call, expected_on='served', expected_off='refused',
                 readers={SCHEDULE_RUN_NOW})


def test_capabilities_no_report_carries_are_never_read_by_schedules():
    """Both readers take the capability from the report definition, so an uncarried key has no read to prove."""
    for key in schedule_unowned():
        assert not [d.key for d in REPORT_REGISTRY.values() if d.required_feature == key], key

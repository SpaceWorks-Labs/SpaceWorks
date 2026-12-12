"""Report schedules read each report's capability switch at claim time and on run-now (round 8, group 2)."""
import pytest
from django.db import connection
from django.urls import reverse
from django.utils import timezone

from apps.operations.models_report_schedules import ReportSchedule
from apps.operations.report_registry import REPORT_REGISTRY
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.round8_readers_census_D13 import SCHEDULE_CLAIM, SCHEDULE_RUN_NOW, schedule_features, schedule_unowned
from tests.census.switches_census_D13 import world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_reports]
FEATURES = schedule_features()


def _definition(feature):
    """The definition carrying this capability, written from the registry rather than the reader."""
    return sorted((d for d in REPORT_REGISTRY.values() if d.required_feature == feature), key=lambda d: d.key)[0]


def _world(feature):
    definition = _definition(feature)
    parts = [part for source in definition.required_modules for part in source.split('|')]
    modules = {'reports'} | {part for part in parts if '.' not in part}
    features = {feature} | {part for part in parts if '.' in part}
    space = world('d13-schedule', modules, features=features)
    schedule = ReportSchedule.objects.create(
        makerspace=space, report_key=definition.key, next_run_at=timezone.now(),
        format=definition.allowed_formats[0], cadence='weekly', is_active=True)
    return space, schedule


@pytest.mark.parametrize('feature', FEATURES)
def test_schedule_claim_reads_the_reports_capability_both_ways(feature):
    from apps.operations.report_schedule_services import _claim
    assert connection.get_autocommit()
    space, schedule = _world(feature)

    def call():
        counts = {'delivered': 0, 'failed': 0, 'skipped': 0}
        claimed = _claim(schedule.pk, timezone.now(), True, counts)
        return (claimed.pk if claimed else None, counts['skipped'])
    reader_cycle(space, 'feature:' + feature, call, expected_on=(schedule.pk, 0), expected_off=(None, 1),
                 readers={SCHEDULE_CLAIM})


@pytest.mark.parametrize('feature', FEATURES)
def test_run_now_refuses_while_the_reports_capability_is_off(feature):
    assert connection.get_autocommit()
    space, schedule = _world(feature)
    client = space._d13_settings_client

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

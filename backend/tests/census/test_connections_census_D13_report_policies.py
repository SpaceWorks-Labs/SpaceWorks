"""ReportDefinition policy interfaces; no synthetic report is registered or run."""
import pytest
from django.db import connection
from django.utils import timezone
from rest_framework.exceptions import APIException

from apps.operations.report_types import ReportDefinition
from tests.census.round4_readers_census_D13 import REPORT_READERS, family_cases
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import world
from tests.return_helpers import make_member

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_reports]
CASES = family_cases(REPORT_READERS, features=True)


@pytest.mark.parametrize('path,function,upstream', CASES,
                         ids=[f + '>' + key for _, f, key in CASES])
def test_report_definition_policy_reader(path, function, upstream):
    from apps.operations.models_report_schedules import ReportSchedule
    assert connection.get_autocommit() and not connection.in_atomic_block
    key = upstream.removeprefix('feature:')
    space = world('d13-report-policy', {'reports'}, features={key})
    actor = make_member('d13-report-policy-manager', space)
    # The public policy functions accept ReportDefinition values. A minimal
    # non-subject definition isolates its feature from independent source gates.
    definition = ReportDefinition(key='d13-policy', builder_path='', fields=(), required_feature=key)
    schedule = ReportSchedule.objects.create(makerspace=space, report_key=definition.key,
        created_by=actor, next_run_at=timezone.now(), recipient_emails=['reports@example.test'])
    retained = (ReportSchedule.objects.filter(pk=schedule.pk),)

    def call():
        space.refresh_from_db()
        schedule.refresh_from_db()
        schedule.makerspace = space
        if function == 'definition_live':
            from apps.operations.report_sources import definition_live
            return definition_live(space, definition)
        if function == '_source_skip_reason':
            from apps.operations.report_schedule_services import _skip_reason
            return _skip_reason(schedule, definition)
        from apps.operations.report_subjects import authorize
        try:
            assert authorize(actor, space, definition, {}) is None
            return ('allowed', space.pk)
        except APIException as exc:
            return (exc.status_code, str(exc.detail['code']), str(exc.detail['feature']))

    on = True if function == 'definition_live' else '' if function == '_source_skip_reason' else ('allowed', space.pk)
    off = False if function == 'definition_live' else (
        'feature_disabled:' + key if function == '_source_skip_reason' else (404, 'feature_disabled', key))
    reader_cycle(space, upstream, call, expected_on=on, expected_off=off,
                 readers={(path, function)}, retained=retained)

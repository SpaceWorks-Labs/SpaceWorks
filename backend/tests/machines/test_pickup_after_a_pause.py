"""A finished job that waited through a pause is chased once, then in the normal rhythm (decision 2398)."""
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone

from apps.machines import job_policy
from apps.machines.job_sweeps import run_job_flow_sweep
from apps.machines.models import MachineServiceRequest as Job
from tests.machines.test_cross_audit_job_conditions_cx9_wp2 import member_world

pytestmark = pytest.mark.django_db(transaction=True)
DAY = timedelta(days=1)


def finished(age, sent=0):
    world = member_world(False)
    space = world.space
    space.enabled_modules = sorted(set(space.enabled_modules) | {"machine_service"})
    space.enabled_features = sorted(set(space.enabled_features) | {job_policy.JOB_REQUESTS})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    row = Job.objects.create(makerspace=space, queue=world.queue, requester=world.member, member=world.member,
                             title="Waiting", status="completed")
    Job.objects.filter(pk=row.pk).update(completed_at=timezone.now() - age, pickup_reminders_sent=sent)
    return row


def sweep(row, later=timedelta(0)):
    with patch("apps.machines.notifications_job_flow.notify_job") as notify:
        run_job_flow_sweep(now=timezone.now() + later)
    row.refresh_from_db()
    return notify.call_count, row.pickup_reminders_sent


@pytest.mark.parametrize("sent", [0, 1], ids=["long_pause", "old_row_half_reminded"])
def test_an_old_job_gets_one_reminder(sent):
    row = finished(90 * DAY, sent)
    assert sweep(row) == (1, 2)
    assert sweep(row) == (0, 2)


def test_the_normal_case_reminds_at_each_step():
    row = finished(3 * DAY + timedelta(hours=1))
    assert sweep(row) == (1, 1)
    assert sweep(row) == (0, 1)
    assert sweep(row, 7 * DAY) == (1, 2)

"""Changing offsets reschedules real offered awards and invalidates former work."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.event_reimbursements import award_workflow
from apps.event_reimbursements.models import GrantAward
from apps.event_reimbursements.reminders import discover_awards, resolve
from apps.integrations.models_timing import NotificationTimingPolicy
from .conftest import cmd
from .helpers import requested
from .test_reminders import schedule

pytestmark = pytest.mark.django_db(transaction=True)


def test_offset_change_discovers_missing_offset_and_disabled_policy_suppresses_existing_work(world):
    grant = requested(world)
    award_workflow.decide(request=world.finance, event_id=world.event.pk, request_id=grant.pk,
        data=cmd(grant.version, outcome="award", amount_minor=10000, currency="INR", reason_code="need_based",
                 expected_award_version=None, expected_pool_version=world.pool.version))
    award = GrantAward.objects.get(request=grant)
    clock = timezone.now()
    policy = NotificationTimingPolicy.objects.create(makerspace=world.space,
        event_options={"reimbursement.award_reminder": {"offsets": [-3600]}})
    subjects = list(discover_awards(world.space, clock, 10, timezone.get_current_timezone()))
    assert len(subjects) == 1
    assert subjects[0].offsets == (-3600,)
    old = schedule(world, "event_reimbursements.award_accept", subjects[0])
    assert list(discover_awards(world.space, clock, 10, timezone.get_current_timezone())) == []
    policy.event_options = {"reimbursement.award_reminder": {"offsets": [-7200]}}
    policy.save(update_fields=["event_options"])
    assert resolve(world.space, old, clock, award=True) is None
    updated = list(discover_awards(world.space, clock, 10, timezone.get_current_timezone()))
    assert len(updated) == 1
    assert updated[0].offsets == (-7200,)
    current = schedule(world, "event_reimbursements.award_accept", updated[0])
    assert resolve(world.space, current, award.accept_by - timedelta(seconds=1), award=True).pk == award.pk
    assert resolve(world.space, current, award.accept_by, award=True) is None
    policy.event_options = {"reimbursement.award_reminder": {"offsets": []}}
    policy.save(update_fields=["event_options"])
    assert list(discover_awards(world.space, clock, 10, timezone.get_current_timezone())) == []
    assert resolve(world.space, current, clock, award=True) is None
    policy.event_options = {"reimbursement.award_reminder": {"offsets": [-7200]}}
    policy.save(update_fields=["event_options"])
    world.space.enabled_modules.remove("event_reimbursements")
    world.space.save(update_fields=["enabled_modules"])
    assert resolve(world.space, current, clock, award=True) is None
    world.space.enabled_modules.append("event_reimbursements")
    world.space.save(update_fields=["enabled_modules"])
    assert resolve(world.space, current, clock, award=True).pk == award.pk

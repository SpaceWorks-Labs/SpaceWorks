"""A charge step that runs after a commit and never ran is done by the refund sweep's second attempt."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events.charge_sweep import TEAM_DUE, missed_steps
from apps.events.programme_charges import find_charge
from tests.hackmoney_local.helpers import projects, world  # noqa: F401

pytestmark = pytest.mark.django_db


def test_team_charge_whose_hook_never_ran_is_raised_by_the_sweep(world):  # noqa: F811
    from tests.hackmoney_local.test_charge_closures import fees_on

    fees_on(world)
    team = projects(world)[0].team
    team.state = "locked"
    team.save()  # the after-commit hook does not run here, as when the worker is killed
    assert AuditLog.objects.filter(action=TEAM_DUE, target_id=str(team.pk)).exists()
    assert find_charge(world.event, "team_registration", team.pk) is None

    steps = dict(missed_steps(world.event.makerspace, since=timezone.now() - timedelta(days=1)))
    steps[("team_registration", team.pk)]()

    assert find_charge(world.event, "team_registration", team.pk) is not None

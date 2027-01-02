"""screens-04 F1 (decision 2200): saving the plan a space already has never restarts its trial."""
from unittest.mock import create_autospec
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
from django.utils import timezone

from apps.managed_hosting import hosting_type, plans
from tests.managed_hosting.test_billing_notifications import billing_world  # noqa: F401


@pytest.fixture
def unit_world(monkeypatch):
    plan = SimpleNamespace(pk=9, trial_days=14)
    previous = SimpleNamespace(plan_id=9, trial_ends_at=None)
    row_model, plan_model = MagicMock(), MagicMock()
    row_model.objects.select_for_update.return_value.filter.return_value.first.return_value = previous
    row_model.objects.update_or_create.return_value = (SimpleNamespace(pk=1), False)
    plan_model.objects.filter.return_value.first.return_value = plan
    lift = Mock()
    monkeypatch.setattr(plans, "transaction", SimpleNamespace(atomic=nullcontext))
    monkeypatch.setattr(plans, "require_platform_superadmin", Mock())
    monkeypatch.setattr(plans, "require_plans_enabled", Mock())
    monkeypatch.setattr(plans, "lock_makerspace", create_autospec(plans.lock_makerspace, return_value=SimpleNamespace(pk=7)))
    monkeypatch.setattr(hosting_type, "require_hosted", Mock())
    monkeypatch.setattr(plans, "HostingPlan", plan_model)
    monkeypatch.setattr(plans, "SpacePlanAssignment", row_model)
    monkeypatch.setattr(plans, "audit", Mock())
    monkeypatch.setattr("apps.space_controls.services_access.lift_read_only", lift)
    return SimpleNamespace(plan=plan, previous=previous, rows=row_model.objects, lift=lift)


def test_the_same_plan_without_a_trial_length_writes_nothing(unit_world):
    assert plans.assign(None, 7, 9) is unit_world.previous
    unit_world.rows.update_or_create.assert_not_called()
    plans.audit.record.assert_not_called()
    unit_world.lift.assert_not_called()


@pytest.mark.parametrize("trial_days", (0, 5))
def test_a_typed_trial_length_still_applies_to_the_same_plan(unit_world, trial_days):
    plans.assign(None, 7, 9, trial_days=trial_days)
    ends = unit_world.rows.update_or_create.call_args.kwargs["defaults"]["trial_ends_at"]
    assert (ends is None) == (trial_days == 0)


def test_another_plan_still_starts_its_own_trial(unit_world):
    unit_world.previous.plan_id = 8
    plans.assign(None, 7, 9)
    assert unit_world.rows.update_or_create.call_args.kwargs["defaults"]["trial_ends_at"] is not None


@pytest.mark.django_db
def test_reassigning_the_same_plan_keeps_the_stored_trial(billing_world):  # noqa: F811
    from apps.managed_hosting.models import HostingPlan, SpacePlanAssignment

    world = billing_world
    plan = HostingPlan.objects.create(key="s04-plan", name="Standard", trial_days=14)
    plans.assign(world.operator, world.space.pk, plan.pk, trial_days=0)
    plans.assign(world.operator, world.space.pk, plan.pk)
    row = SpacePlanAssignment.objects.get(makerspace=world.space)
    assert row.trial_ends_at is None
    ends = timezone.now() + timedelta(days=3)
    SpacePlanAssignment.objects.filter(pk=row.pk).update(trial_ends_at=ends)
    plans.assign(world.operator, world.space.pk, plan.pk)
    row.refresh_from_db()
    assert row.trial_ends_at == ends

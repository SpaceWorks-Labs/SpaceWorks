"""Flow audit 1.0.0 (FLOW-PLATFORM): hosting plans, trials, billing and the own/hosted switch in awkward states."""
from datetime import date, timedelta

import pytest
from django.db import connection

from apps.audit.models import AuditLog
from apps.managed_hosting import billing, hosting_type, plans, trials
from apps.managed_hosting.models import HostingInvoice, HostingPlan, SpacePlanAssignment
from apps.space_controls.models import SpaceControlState
from apps.space_controls.services_access import set_read_only

from .helpers import space, superadmin

pytestmark = pytest.mark.django_db


@pytest.fixture
def world(managed):
    managed.MANAGED_PLANS_ENABLED = True
    lab = space()
    plan = HostingPlan.objects.create(key="community", name="Community", trial_days=14)
    return type("World", (), dict(lab=lab, root=superadmin(), plan=plan))


def test_sweep_copy_taken_before_a_plan_reassignment_cannot_expire_the_restarted_trial(world):
    first = plans.assign(world.root, world.lab.pk, world.plan.pk, trial_days=2)
    stale = SpacePlanAssignment.objects.select_related("makerspace", "plan").get(pk=first.pk)
    old_end = stale.trial_ends_at
    plans.assign(world.root, world.lab.pk, world.plan.pk, trial_days=30)  # the operator restarts the trial
    assert trials.expire(stale, old_end + timedelta(minutes=1)) is False
    assert SpacePlanAssignment.objects.get(pk=first.pk).trial_expired_at is None
    assert not SpaceControlState.objects.filter(makerspace=world.lab, read_only_at__isnull=False).exists()
    assert not AuditLog.objects.filter(action="managed_hosting.trial_expired").exists()


def test_sweep_copy_cannot_send_a_reminder_for_a_trial_that_was_restarted(world, mailbox,
                                                                         django_capture_on_commit_callbacks):
    first = plans.assign(world.root, world.lab.pk, world.plan.pk, trial_days=2)
    stale = SpacePlanAssignment.objects.select_related("makerspace", "plan").get(pk=first.pk)
    plans.assign(world.root, world.lab.pk, world.plan.pk, trial_days=30)
    with django_capture_on_commit_callbacks(execute=True):
        assert trials.remind(stale, stale.trial_ends_at - timedelta(hours=12)) is False
    assert not mailbox
    assert SpacePlanAssignment.objects.get(pk=first.pk).reminders_sent == []


def test_a_trial_that_really_ended_still_expires_once(world):
    row = plans.assign(world.root, world.lab.pk, world.plan.pk, trial_days=1)
    later = row.trial_ends_at + timedelta(minutes=1)
    assert trials.expire(row, later) is True
    assert trials.expire(row, later) is False
    assert AuditLog.objects.filter(action="managed_hosting.trial_expired").count() == 1


def test_a_space_made_own_is_released_from_the_trial_read_only_the_hosting_machinery_set(world):
    hosting_type.set_type(world.root, world.lab, hosting_type.HOSTED)
    row = plans.assign(world.root, world.lab.pk, world.plan.pk, trial_days=1)
    trials.expire(row, row.trial_ends_at + timedelta(minutes=1))
    assert SpaceControlState.objects.get(makerspace=world.lab).read_only_source == "trial_expired"
    hosting_type.set_type(world.root, world.lab, hosting_type.OWN)
    assert SpaceControlState.objects.get(makerspace=world.lab).read_only_at is None
    assert AuditLog.objects.filter(action="space_control.read_only_lifted", makerspace=world.lab).count() == 1


def test_a_space_made_own_keeps_a_read_only_the_operator_set_by_hand(world):
    hosting_type.set_type(world.root, world.lab, hosting_type.HOSTED)
    set_read_only(world.root, world.lab.pk, "Paused for review by the operator.")
    hosting_type.set_type(world.root, world.lab, hosting_type.OWN)
    state = SpaceControlState.objects.get(makerspace=world.lab)
    assert state.read_only_at is not None and state.read_only_source == "manual"


def test_invoice_numbering_is_serialized_across_spaces_by_a_transaction_lock(world):
    hosting_type.set_type(world.root, world.lab, hosting_type.HOSTED)
    billing.create_invoice(world.root, {"makerspace_id": world.lab.pk, "amount_minor": 5000, "currency": "usd",
                                        "description": "Hosting, November", "due_on": date.today()})
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND pid = pg_backend_pid()")
        assert cursor.fetchone()[0] >= 1  # held until commit, so another space's invoice waits for its number
    assert HostingInvoice.objects.get().number.endswith("-00001")

"""GAP-MEMBER3B (1150): the five `/control/` space-control actions, allowed and refused rows with exact messages.

Each action calls the same service the web console calls, so these tests pin what the OPERATOR sees: an allowed row changes
state and writes one audit row; a refused row (wrong state, short reason) shows the service's exact message, changes nothing
and writes nothing. A person without the superuser session never reaches the action at all.
"""
from datetime import date, timedelta

import pytest
from django.test import Client
from django.urls import reverse

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace
from apps.space_controls.models import SpaceControlState
from tests.accounts.reauth_helpers import force_recent_control_login
from tests.return_helpers import make_member, make_space, make_user

pytestmark = pytest.mark.django_db
REASON = "Paused while the platform reviews a report."


def _operator(name="gm3x-ctl-super"):
    user = make_user(name, role=User.Role.SUPERADMIN, access_status=User.AccessStatus.ACTIVE, is_staff=True, is_superuser=True)
    client = Client(HTTP_HOST="localhost")
    force_recent_control_login(client, user)
    return client


def _act(client, action, space, **extra):
    data = {"action": action, "_selected_action": [space.pk], **extra}
    response = client.post(reverse("admin:makerspaces_makerspace_changelist"), data, follow=True)
    return response.status_code, [str(m) for m in response.context["messages"]]


def _confirm(client, action, space, reason=REASON):
    return _act(client, action, space, confirm_control="1", reason=reason, index="0")


def _audits(space, action):
    return AuditLog.objects.filter(makerspace=space, action=action).count()


def test_suspend_needs_a_reason_pauses_an_active_space_once_and_refuses_a_paused_one():
    client, space = _operator(), make_space("gm3x-ctl-suspend")
    status, messages = _confirm(client, "suspend_makerspaces", space, reason="short")
    assert status == 200 and any("Give a reason of 10 to 500 characters." in m for m in messages)
    space.refresh_from_db()
    assert space.lifecycle_state == Makerspace.LifecycleState.ACTIVE
    _, messages = _confirm(client, "suspend_makerspaces", space)
    assert [m for m in messages if m.startswith("Paused ")] == [f"Paused {space.name}."]
    space.refresh_from_db()
    assert space.lifecycle_state == Makerspace.LifecycleState.SUSPENDED
    _, messages = _confirm(client, "suspend_makerspaces", space)
    assert any("Only an active space can be paused." in m for m in messages)
    assert _audits(space, "space_control.suspended") == 1


def test_unsuspend_restores_a_paused_space_once_and_refuses_an_active_one():
    client, space = _operator(), make_space("gm3x-ctl-unsuspend")
    _, messages = _act(client, "unsuspend_makerspaces", space)
    assert any("This space is not paused." in m for m in messages)
    _confirm(client, "suspend_makerspaces", space)
    _, messages = _act(client, "unsuspend_makerspaces", space)
    assert [m for m in messages if m.startswith("Unblocked ")] == [f"Unblocked {space.name}."]
    space.refresh_from_db()
    assert space.lifecycle_state == Makerspace.LifecycleState.ACTIVE
    _, messages = _act(client, "unsuspend_makerspaces", space)
    assert any("This space is not paused." in m for m in messages)
    assert (_audits(space, "space_control.suspended"), _audits(space, "space_control.unsuspended")) == (1, 1)


def test_read_only_is_set_once_lifted_once_and_each_wrong_state_shows_its_exact_message():
    client, space = _operator(), make_space("gm3x-ctl-readonly")
    _, messages = _act(client, "lift_read_only_makerspaces", space)
    assert any("This space is not read-only." in m for m in messages)
    _confirm(client, "read_only_makerspaces", space, reason="Export freeze while the audit runs.")
    assert SpaceControlState.objects.get(makerspace=space).read_only_at is not None
    _, messages = _confirm(client, "read_only_makerspaces", space, reason="Export freeze while the audit runs.")
    assert any("This space is already read-only." in m for m in messages)
    _, messages = _act(client, "lift_read_only_makerspaces", space)
    assert [m for m in messages if m.startswith("Ended read-only mode for ")] == [f"Ended read-only mode for {space.name}."]
    assert SpaceControlState.objects.get(makerspace=space).read_only_at is None
    assert (_audits(space, "space_control.read_only_enabled"), _audits(space, "space_control.read_only_lifted")) == (1, 1)


def test_cancelling_a_schedule_clears_it_once_and_a_space_without_one_is_refused_with_the_exact_message():
    client, space = _operator(), make_space("gm3x-ctl-schedule")
    _, messages = _act(client, "cancel_makerspace_schedules", space)
    assert any("This space has no scheduled archive or purge." in m for m in messages)
    state, _ = SpaceControlState.objects.get_or_create(makerspace=space)
    state.archive_on = date.today() + timedelta(days=30)
    state.save(update_fields=["archive_on"])
    _, messages = _act(client, "cancel_makerspace_schedules", space)
    assert [m for m in messages if m.startswith("Cancelled the schedule of ")] == [f"Cancelled the schedule of {space.name}."]
    assert not SpaceControlState.objects.get(makerspace=space).has_schedule
    _, messages = _act(client, "cancel_makerspace_schedules", space)
    assert any("This space has no scheduled archive or purge." in m for m in messages)
    assert _audits(space, "space_control.schedule_cancelled") == 1


@pytest.mark.parametrize("action", ["suspend_makerspaces", "unsuspend_makerspaces", "read_only_makerspaces",
                                    "lift_read_only_makerspaces", "cancel_makerspace_schedules"])
def test_a_staff_manager_is_403_and_an_anonymous_visitor_is_sent_to_login_and_nothing_changes(action):
    space = make_space("gm3x-ctl-roles-" + action[:8])
    manager = make_member("gm3x-ctl-roles-sm-" + action[:8], space)
    client = Client(HTTP_HOST="localhost")
    url = reverse("admin:makerspaces_makerspace_changelist")
    data = {"action": action, "_selected_action": [space.pk], "confirm_control": "1", "reason": REASON}
    anonymous = client.post(url, data)
    assert anonymous.status_code == 302 and reverse("admin:login") in anonymous["Location"]
    client.force_login(manager)
    staff = client.post(url, data)
    assert staff.status_code == 403
    space.refresh_from_db()
    assert space.lifecycle_state == Makerspace.LifecycleState.ACTIVE
    assert not AuditLog.objects.filter(makerspace=space, action__startswith="space_control.").exists()

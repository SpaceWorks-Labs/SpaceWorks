"""backend-B09-r6 F2, decision 2337: a schedule of a names report belongs to someone whose access lasts."""

from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from rest_framework.exceptions import PermissionDenied

from apps.operations import report_schedule_holders as holders
from apps.operations import report_schedule_services as services
from apps.operations import serializers_report_schedules as serializers
from apps.operations.report_registry import REPORT_REGISTRY

NAMES = SimpleNamespace(key="r", identity_bearing=True, platform_only=False, exportable=True, schedulable=True,
                        allowed_formats=("csv",), required_action="view")
PLAIN = SimpleNamespace(**{**vars(NAMES), "identity_bearing": False})


@pytest.fixture
def who():
    """(superadmin, space staff)"""
    state = {"superadmin": True, "staff": False}
    with patch.object(holders, "is_platform_superadmin", side_effect=lambda user: state["superadmin"]), \
            patch.object(holders, "is_space_staff", side_effect=lambda user, space: state["staff"]):
        yield state


def _schedule():
    return SimpleNamespace(pk=7, filters={}, format="csv", created_by=object(), makerspace_id=4, makerspace=None,
                           report_key="r", cadence="daily", next_run_at=1, last_run_at=None, save=MagicMock())


def test_only_space_staff_may_hold_a_schedule_with_names(who):
    with pytest.raises(PermissionDenied) as caught:
        holders.require_holder(object(), 4, NAMES)
    assert caught.value.detail["code"] == "schedule_needs_space_staff"
    holders.require_holder(object(), 4, PLAIN)  # no names: no window, no refusal
    who["staff"] = True
    holders.require_holder(object(), 4, NAMES)
    who.update(superadmin=False, staff=False)
    holders.require_holder(object(), 4, NAMES)  # the space's own people


def test_the_cash_report_names_a_collector():
    assert holders.holds_names(REPORT_REGISTRY["cash-in-hand"])


def test_the_runner_and_the_list_give_the_true_reason(who):
    with patch.object(services, "_source_skip_reason", return_value=""), \
            patch.object(services.rbac, "can", return_value=True), \
            patch("apps.admin_api.permissions.active_user", return_value=True):
        assert services._skip_reason(_schedule(), NAMES) == "creator_not_space_staff"
        assert services._skip_reason(_schedule(), PLAIN) == ""
        with patch.dict(serializers.REPORT_REGISTRY, {"r": NAMES}):
            assert serializers.ReportScheduleSerializer().get_blocked_reason(_schedule()) == "creator_not_space_staff"


def test_a_skipped_run_is_not_recorded_as_a_run_and_tells_the_managers():
    schedule = _schedule()
    with patch.object(services.transaction, "atomic", nullcontext), \
            patch.object(services.rbac, "scope_for_scheduled_work"), \
            patch.object(services, "lock_audited_rows") as lock, \
            patch.object(services, "advance_next_run", return_value=9), patch.object(services, "audit"), \
            patch.object(services, "_skip_reason", return_value="creator_not_space_staff"), \
            patch.object(services.holders, "tell_managers") as told:
        lock.return_value.first.return_value = schedule
        counts = {"skipped": 0}
        assert services._claim(7, 5, False, counts) is None
    assert (schedule.next_run_at, schedule.last_run_at, counts["skipped"]) == (9, None, 1)
    told.assert_called_once_with(schedule, "creator_not_space_staff")


@pytest.mark.parametrize("already,notices", [(False, 1), (True, 0)])
def test_the_managers_are_told_once(already, notices):
    with patch.object(holders.AuditLog.objects, "filter") as earlier, patch.object(holders.audit, "record"), \
            patch("apps.notifications.models.Notification.objects.create") as create, \
            patch("apps.integrations.notification_links.local_link", return_value="/x"), \
            patch("config.locale_resolution.override_for", return_value=nullcontext()):
        earlier.return_value.exists.return_value = already
        holders.tell_managers(_schedule(), holders.NOT_SPACE_STAFF)
    assert create.call_count == notices


def test_taking_over_makes_the_manager_the_owner_and_is_audited():
    schedule, manager = _schedule(), object()
    with patch.object(holders.transaction, "atomic", nullcontext), patch.object(holders.audit, "record") as record:
        holders.take_over(schedule, manager)
    assert schedule.created_by is manager
    assert record.call_args.args[:2] == (manager, "report_schedule.taken_over")

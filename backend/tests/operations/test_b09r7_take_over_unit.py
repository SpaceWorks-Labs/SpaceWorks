"""backend-B09-r7 F1 and F3: a take-over keeps only confirmed recipients, and an ownerless schedule has one."""

from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from rest_framework.views import APIView

from apps.accounts import reauthentication_permissions
from apps.accounts.models import User
from apps.audit.services import _sanitize_meta
from apps.operations import report_schedule_holders as holders
from apps.operations import serializers_report_schedules as serializers
from apps.operations.views_report_schedules import ReportScheduleTakeOverView

NAMES = SimpleNamespace(key="r", identity_bearing=True, required_action="view")


def _schedule(creator=None):
    room = SimpleNamespace(pk=3, label="Desk room")
    return SimpleNamespace(pk=7, report_key="r", makerspace_id=4, makerspace=None, created_by=creator,
                           recipient_emails=["Old@x.test", "root@x.test", "auditor@x.test", "other@x.test"],
                           recipient_roles=["treasurer"], recipient_actions=["view_finance"], destination=room,
                           is_active=False, save=MagicMock())


def _take(schedule, confirmed):
    ids = {"root@x.test": 8, "auditor@x.test": 11, "old@x.test": 12}

    def accounts(address__in):
        return [SimpleNamespace(address=a, pk=ids[a]) for a in sorted(address__in) if a in ids]
    with patch.object(User, "objects") as users, patch.object(holders, "is_platform_superadmin", return_value=True), \
            patch.object(holders, "is_space_staff", return_value=False), \
            patch.object(holders.transaction, "atomic", nullcontext), patch.object(holders.audit, "record") as record, \
            patch.object(holders.transaction, "on_commit", lambda function, robust=False: function()), \
            patch.object(holders, "_tell_dropped") as told:
        users.annotate.return_value.filter.side_effect = accounts
        holders.is_platform_superadmin.side_effect = lambda user: user.address == "root@x.test"
        holders.take_over(schedule, "manager", confirmed)
    meta = record.call_args.kwargs["meta"]
    expected = [((schedule, meta["dropped_count"]),)] if meta["dropped_count"] else []
    assert [(call.args,) for call in told.call_args_list] == expected  # D15: told once, only when someone was removed
    return meta


def test_only_confirmed_recipients_stay_and_the_old_owner_never_does():
    schedule = _schedule(SimpleNamespace(email="old@x.test"))
    meta = _take(schedule, {"recipient_emails": ["old@x.test", "root@x.test", "auditor@x.test"]})
    assert schedule.created_by == "manager"
    assert schedule.recipient_emails == ["auditor@x.test"]
    assert (schedule.recipient_roles, schedule.recipient_actions, schedule.destination) == ([], [], None)
    assert schedule.is_active
    assert (meta["kept_count"], meta["kept_user_ids"]) == (1, [11])
    assert (meta["dropped_count"], meta["dropped_user_ids"]) == (6, [8, 12])
    assert (meta["dropped_roles"], meta["dropped_destination_ids"]) == (["treasurer"], [3])
    stored = str(_sanitize_meta(meta))
    assert "@" not in stored and "Desk room" not in stored


def test_confirming_nobody_leaves_it_paused():
    schedule = _schedule()
    _take(schedule, {})
    assert (schedule.recipient_emails, schedule.destination, schedule.is_active) == ([], None, False)


def test_the_room_stays_only_when_it_is_the_one_confirmed():
    schedule = _schedule()
    room = schedule.destination
    _take(schedule, {"destination": 3})
    assert schedule.destination is room and schedule.is_active


def test_taking_over_asks_for_a_recent_sign_in():
    with patch.object(APIView, "initial"), patch.object(reauthentication_permissions, "require_recent_reauth") as asked:
        ReportScheduleTakeOverView().initial(SimpleNamespace(method="POST"))
    asked.assert_called_once()


@pytest.mark.parametrize("creator", [None, SimpleNamespace(email="gone@x.test")])
def test_a_manager_can_take_over_when_the_owner_left_or_lost_the_right(creator):
    schedule = _schedule(creator)
    context = {"request": SimpleNamespace(user=object())}
    with patch.dict(serializers.REPORT_REGISTRY, {"r": NAMES}), \
            patch("apps.admin_api.permissions.active_user", return_value=True), \
            patch.object(holders.rbac, "can", return_value=False), \
            patch.object(holders, "may_take_over", return_value=True):
        assert holders.owner_reason(schedule, NAMES) == "creator_lacks_action"
        assert serializers.ReportScheduleSerializer(context=context).get_can_take_over(schedule)


@pytest.mark.parametrize("last,notices", [(None, 1), ("report_schedule.paused", 0), ("report_schedule.taken_over", 1)])
def test_the_space_is_told_once_for_each_time_the_owner_is_lost(last, notices):
    with patch.object(holders.AuditLog.objects, "filter") as earlier, patch.object(holders.audit, "record"), \
            patch("apps.notifications.models.Notification.objects.create") as create, \
            patch("apps.integrations.notification_links.local_link", return_value="/x"), \
            patch("config.locale_resolution.override_for", return_value=nullcontext()):
        earlier.return_value.order_by.return_value.values_list.return_value.first.return_value = last
        holders.tell_managers(_schedule(), "creator_lacks_action")
    assert create.call_count == notices

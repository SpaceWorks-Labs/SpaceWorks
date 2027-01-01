"""unit-scope-wider-3 r5 F1: a room belongs to the whole space, so staff limited to one unit send no report there.

The case marked `django_db` needs PostgreSQL; the others do not.
"""
import threading
from contextlib import nullcontext
from types import SimpleNamespace as NS

import pytest
from django.db import connections, transaction

from apps.integrations import dispatch_channels
from apps.operations import views_report_schedules as views
from apps.operations.models_report_schedules import ReportSchedule
from apps.operations.report_registry import REPORT_REGISTRY
from apps.operations.serializers_report_schedules import ReportScheduleSerializer
from tests.support.concurrency import _BoundedThreadPoolExecutor as ThreadPoolExecutor
from tests.admin_api.unit_scope_3_support import (  # noqa: F401
    A, ACTOR, SPACE, forbids, limits, refused, three,
)

ROOM, OTHER = (NS(pk=pk, makerspace_id=SPACE.pk, channel="slack") for pk in (21, 22))
KEY = next(key for key, row in REPORT_REGISTRY.items() if row.schedulable and row.required_action == A.VIEW_AUDIT
           and not row.required_modules and not row.required_feature and not row.identity_bearing)


def _slack_room(space):
    from apps.integrations.models_destinations import NotificationDestination
    from apps.makerspaces.secrets import encrypt_value
    return NotificationDestination.objects.create(
        makerspace=space, channel="slack", label="Room",
        webhook_url=encrypt_value("https://hooks.slack.com/services/T000/B000/room"))


def _chooser(monkeypatch, saved=None):
    monkeypatch.setattr(dispatch_channels, "channel_module_blocks", lambda space, channel: False)
    serializer = ReportScheduleSerializer()
    serializer.instance = saved
    serializer._context = {"makerspace": SPACE, "request": NS(user=ACTOR)}
    return serializer.validate_destination


def test_only_whole_space_staff_choose_a_room(limits, monkeypatch):  # noqa: F811
    choose = _chooser(monkeypatch)
    assert choose(ROOM) is ROOM
    limits.held = {A.VIEW_AUDIT}  # no manager, no unit limit: schedules reports as before
    assert choose(ROOM) is ROOM
    limits.narrow = {A.MANAGE_MAKERSPACE}
    assert refused(choose, ROOM)
    assert choose(None) is None


def test_a_room_already_chosen_stays_and_a_changed_one_is_refused(limits, monkeypatch):  # noqa: F811
    limits.narrow = {A.MANAGE_MAKERSPACE}
    choose = _chooser(monkeypatch, saved=NS(destination_id=ROOM.pk))
    assert choose(ROOM) is ROOM
    assert refused(choose, OTHER)


@pytest.mark.parametrize("room, narrow, runs", [(21, True, False), (None, True, True), (21, False, True)])
def test_run_now_asks_again_when_the_schedule_has_a_room(room, narrow, runs, limits, monkeypatch):  # noqa: F811
    schedule = NS(pk=5, makerspace_id=SPACE.pk, makerspace=SPACE, report_key=KEY, destination_id=room)
    ran = []
    monkeypatch.setattr(views, "_scoped_schedule", lambda user, pk, **_session: schedule)
    monkeypatch.setattr(views, "require_action", lambda *a: None)
    monkeypatch.setattr(views.holders, "require_holder", lambda *a: None)
    monkeypatch.setattr(views, "run_schedule", lambda pk, **k: ran.append(pk))  # None: "skipped", 409
    limits.narrow = {A.MANAGE_MAKERSPACE} if narrow else set()
    call = views.ReportScheduleRunNowView().post
    if runs:
        assert call(NS(user=ACTOR), 5).status_code == 409
    else:
        assert refused(call, NS(user=ACTOR), 5)
    assert ran == ([5] if runs else [])


@pytest.mark.parametrize("changes, passes", [
    ({"report_key": "summary"}, False), ({"cadence": "daily"}, False), ({"filters": {"window_days": 9}}, False),
    ({"condition": {}}, False), ({"next_run_at": 2}, False), ({"is_active": True}, False),
    ({"destination": None, "report_key": "summary"}, False),
    ({"is_active": False}, True), ({"destination": None}, True), ({"is_active": False, "destination": None}, True)])
def test_a_schedule_with_a_room_is_changed_for_the_whole_space(changes, passes, limits):  # noqa: F811
    with_room, without = (NS(makerspace_id=SPACE.pk, destination_id=room) for room in (21, None))
    views._require_room_change(ACTOR, with_room, changes)
    limits.narrow = {A.MANAGE_MAKERSPACE}
    views._require_room_change(ACTOR, without, changes)
    if passes:
        views._require_room_change(ACTOR, with_room, changes)
    else:
        assert refused(views._require_room_change, ACTOR, with_room, changes)


@pytest.mark.parametrize("narrow, status", [(True, 403), (False, 200)])
def test_an_old_room_id_is_judged_against_the_locked_row(narrow, status, limits, monkeypatch):  # noqa: F811
    """The schedule was read with its room; a full manager took the room out before this change got the lock."""
    monkeypatch.setattr(dispatch_channels, "channel_module_blocks", lambda space, channel: False)
    read, now = (NS(pk=5, makerspace_id=SPACE.pk, makerspace=SPACE, report_key=KEY, destination_id=room)
                 for room in (ROOM.pk, None))
    locks, saved = [], []

    class Serializer:
        """The real rule for a room, without the fields that ask the database."""
        def __init__(self, instance, data=None, partial=False, context=None):
            self.instance, self.sent, self.context, self.data = instance, data, context, {}

        def is_valid(self, raise_exception):
            rule = ReportScheduleSerializer()
            rule.instance, rule._context = self.instance, self.context
            self.validated_data = {"destination": rule.validate_destination(self.sent["destination"])}

        def save(self):
            saved.append(self.instance)
            return self.instance

    class Rows:
        def select_for_update(self):
            locks.append("row")
            return self

        def get(self, **lookup):
            return now

    monkeypatch.setattr(views, "transaction", NS(atomic=nullcontext))
    monkeypatch.setattr(views, "lock_makerspaces", lambda ids, role: locks.append(role))
    monkeypatch.setattr(views, "ReportSchedule", NS(objects=Rows()))
    monkeypatch.setattr(views, "get_object_or_404", lambda rows, **lookup: rows.get(**lookup))
    monkeypatch.setattr(views, "_scoped_schedule", lambda user, pk, **_session: now if locks else read)
    monkeypatch.setattr(views, "ReportScheduleSerializer", Serializer)
    monkeypatch.setattr(views.holders, "require_holder", lambda *a: None)
    monkeypatch.setattr(views.audit, "record", lambda *a, **k: None)
    limits.narrow = {A.MANAGE_MAKERSPACE} if narrow else set()
    call, request = views.ReportScheduleDetailView().patch, NS(user=ACTOR, data={"destination": ROOM})
    if status == 403:
        assert refused(call, request, 5)
        assert saved == []
    else:
        assert call(request, 5).status_code == status
        assert saved == [now]
    assert locks == ["write", "row"]


@pytest.mark.django_db(transaction=True)
def test_a_room_removed_during_the_request_is_not_put_back():
    """Race: the limited manager's request waits for the row while a full manager's change takes the room out."""
    from apps.core.lock_order import lock_makerspaces
    world, lead, boss, unlimit = three("report-room-race", modules=("reports", "slack"))
    room = _slack_room(world.space)
    made = lead.post(f"/api/v1/admin/makerspaces/{world.space.pk}/report-schedules",
                     {"report_key": KEY, "cadence": "daily", "recipient_emails": ["a@example.org"]}, format="json")
    assert made.status_code == 201, made.json()
    row = ReportSchedule.objects.filter(pk=made.json()["id"])
    row.update(destination=room)
    waiting = threading.Event()
    scoped = views._scoped_schedule

    def read_then_wait(user, pk, **session):
        found = scoped(user, pk, **session)
        waiting.set()  # the first read is done; the lock comes next
        return found

    def put_back():
        try:
            return lead.patch(f"/api/v1/admin/report-schedules/{made.json()['id']}", {"destination": room.pk}, format="json")
        finally:
            connections.close_all()

    with pytest.MonkeyPatch.context() as patch, ThreadPoolExecutor(max_workers=1) as pool:
        patch.setattr(views, "_scoped_schedule", read_then_wait)
        with transaction.atomic():
            lock_makerspaces((world.space.pk,), role="write")
            ReportSchedule.objects.select_for_update().get(pk=made.json()["id"])
            answer = pool.submit(put_back)
            assert waiting.wait(10)
            row.update(destination=None)
        assert forbids(answer.result(timeout=20))
    assert row.get().destination_id is None


@pytest.mark.django_db(transaction=True)
def test_the_routes_refuse_a_room_to_a_limited_manager_only():
    world, lead, boss, unlimit = three("report-rooms", modules=("reports", "slack"))
    room = _slack_room(world.space)
    url = f"/api/v1/admin/makerspaces/{world.space.pk}/report-schedules"
    body = {"report_key": KEY, "cadence": "daily", "recipient_emails": ["a@example.org"]}
    with_room = {**body, "destination": room.pk}

    assert forbids(lead.post(url, with_room, format="json"))
    assert not ReportSchedule.objects.exists()
    made = lead.post(url, body, format="json")
    assert made.status_code == 201, made.json()
    own = f"/api/v1/admin/report-schedules/{made.json()['id']}"
    assert forbids(lead.patch(own, {"destination": room.pk}, format="json"))
    assert ReportSchedule.objects.get().destination_id is None
    kept = boss.post(url, with_room, format="json")
    assert kept.status_code == 201, kept.json()
    ReportSchedule.objects.filter(pk=made.json()["id"]).update(destination=room)
    assert forbids(lead.post(f"{own}/run-now"))
    assert lead.patch(own, {"is_active": False}, format="json").status_code == 200  # pausing stays open
    for change in ({"is_active": True}, {"cadence": "weekly"}, {"next_run_at": "2030-01-01T00:00:00Z"},
                   {"report_key": KEY}, {"filters": {"window_days": 9}}, {"condition": {"non_empty": True}}):
        assert forbids(lead.patch(own, change, format="json")), change
    assert ReportSchedule.objects.get(pk=made.json()["id"]).is_active is False
    assert lead.patch(own, {"destination": None}, format="json").status_code == 200  # so does taking the room out
    assert ReportSchedule.objects.get(pk=made.json()["id"]).destination_id is None
    unlimit()
    assert lead.post(url, with_room, format="json").status_code == 201

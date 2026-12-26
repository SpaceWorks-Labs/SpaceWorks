"""unit-scope-wider-3 r5 F1: a room belongs to the whole space, so staff limited to one unit send no report there.

The case marked `django_db` needs PostgreSQL; the others do not.
"""
from types import SimpleNamespace as NS

import pytest

from apps.integrations import dispatch_channels
from apps.operations import views_report_schedules as views
from apps.operations.models_report_schedules import ReportSchedule
from apps.operations.report_registry import REPORT_REGISTRY
from apps.operations.serializers_report_schedules import ReportScheduleSerializer
from tests.admin_api.unit_scope_3_support import (  # noqa: F401
    A, ACTOR, SPACE, forbids, limits, refused, three,
)

ROOM, OTHER = (NS(pk=pk, makerspace_id=SPACE.pk, channel="slack") for pk in (21, 22))
KEY = next(key for key, row in REPORT_REGISTRY.items() if row.schedulable and row.required_action == A.VIEW_AUDIT
           and not row.required_modules and not row.required_feature and not row.identity_bearing)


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
    monkeypatch.setattr(views, "_scoped_schedule", lambda user, pk: schedule)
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


@pytest.mark.django_db(transaction=True)
def test_the_routes_refuse_a_room_to_a_limited_manager_only():
    from apps.integrations.models_destinations import NotificationDestination
    world, lead, boss, unlimit = three("report-rooms", modules=("reports", "slack"))
    room = NotificationDestination.objects.create(makerspace=world.space, channel="slack", label="Room")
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
    assert lead.patch(own, {"is_active": False}, format="json").status_code == 200  # what is set stays editable
    unlimit()
    assert lead.post(url, with_room, format="json").status_code == 201

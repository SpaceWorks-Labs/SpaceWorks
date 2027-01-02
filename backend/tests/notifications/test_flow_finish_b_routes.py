"""MEMBER-FINISH-B (1221): the notification write routes, each addressed by its own URL name.

The cx11b G6 shards (`test_staff_routes_cx11b_g6.py`, `test_inbox_routes_cx11b_g6.py`) already prove these routes through
one shared `cycle` (exact effect, audit actions, switch off, foreign probe) but build every URL by string concatenation
over a per-operation table, so the citation scan cannot tell which route a case drives. The cases here are the same
contracts for the routes the guard listed, with the URL resolved by `reverse()`.
"""
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace, MembershipPlan
from apps.notifications.models import Notification
from apps.notifications.models_broadcasts import MemberBroadcast
from apps.notifications.models_inbox import NotificationInboxRow
from apps.notifications.models_notices import SpaceNotice
from tests.accounts.account_factories import make_staff
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.notifications.routes_support_cx11b_g6 import cycle, hidden, send, world
from tests.payments.account_helpers import make_payer
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications]
NATIVE = pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])


@NATIVE
def test_the_legacy_mark_read_route_reads_one_row_audits_it_and_hides_it_from_a_foreign_manager(native, monkeypatch):
    space, _actor, client, _stranger, foreign = world(native, staff=True)
    now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    row = Notification.objects.create(makerspace=space, title="FB legacy notice", body="Retained body")
    url = reverse("notifications:notifications-read", args=[space.pk, row.pk])

    def check(response):
        row.refresh_from_db()
        assert response.data["id"] == row.pk and row.read_at == now

    cycle(space, "notifications", lambda: send(client, "post", url), check, off=(404, "module_disabled"),
          actions=("notification.read",), probes=[hidden(lambda: send(foreign, "post", url), native_staff=native)])


@NATIVE
def test_the_legacy_read_all_route_marks_the_spaces_rows_audits_once_and_hides_from_a_foreign_manager(native, monkeypatch):
    space, _actor, client, _stranger, foreign = world(native, staff=True)
    now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    row = Notification.objects.create(makerspace=space, title="FB legacy notice", body="Retained body")
    url = reverse("notifications:notifications-read-all", args=[space.pk])

    def check(response):
        row.refresh_from_db()
        assert response.data == {"updated": 1} and row.read_at == now

    cycle(space, "notifications", lambda: send(client, "post", url), check, off=(404, "module_disabled"),
          actions=("notification.read_all",), probes=[hidden(lambda: send(foreign, "post", url), native_staff=native)])


@NATIVE
@pytest.mark.parametrize("key", ["member_accounts", "membership", "notifications", "membership.broadcasts"])
def test_a_broadcast_is_created_for_its_recipients_and_refused_under_each_switch_and_to_a_foreign_manager(key, native):
    space, actor, client, _stranger, foreign = world(native, staff=True)
    member = make_payer("fb-recipient-" + uuid4().hex[:8], space)
    MembershipPlan.objects.create(makerspace=space, name="FB retained plan", interval="monthly")
    url = reverse("notifications:broadcast-create", args=[space.pk])
    body = {"title": "FB broadcast", "body": "Meet in the annex"}
    before = MemberBroadcast.objects.count()

    def check(response):
        assert MemberBroadcast.objects.count() == before + 1
        saved = MemberBroadcast.objects.get(pk=response.data["broadcast"]["id"])
        assert (saved.title, saved.body, saved.created_by_id, saved.makerspace_id) == (
            "FB broadcast", "Meet in the annex", actor.pk, space.pk)
        assert response.data["recipients"] == 1
        from apps.integrations.models_contract import NotificationEnvelope
        assert list(NotificationEnvelope.objects.filter(source_kind="membership.broadcast", source_id=str(saved.pk))
                    .values_list("recipient_id", "feature", "event")) == [(member.pk, "members", "broadcast")]

    cycle(space, key, lambda: send(client, "post", url, body), check, on=(201, None),
          off=(404, "feature_disabled" if "." in key else "module_disabled"),
          actions=("notification.broadcast_created",),
          probes=[hidden(lambda: send(foreign, "post", url, body), native_staff=native)])


@NATIVE
@pytest.mark.parametrize("key", ["notifications", "notifications.member_inbox"])
def test_the_inbox_read_all_route_marks_only_the_callers_rows_and_is_refused_under_each_switch_and_to_a_foreigner(
        key, native, monkeypatch):
    space, person, client, _stranger, foreign = world(native)
    now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    row = NotificationInboxRow.objects.create(makerspace=space, user=person, feature="hardware_requests",
        event="issued", event_key=uuid4(), audience="member", title="FB addressed notice", summary="Only its owner")
    peer = make_payer("fb-peer-" + uuid4().hex[:8], space)
    peers = NotificationInboxRow.objects.create(makerspace=space, user=peer, feature="hardware_requests",
        event="issued", event_key=uuid4(), audience="member", title="FB peer notice")
    url = reverse("notifications:inbox-read-all", args=[space.pk])

    def check(response):
        row.refresh_from_db()
        peers.refresh_from_db()
        assert response.data == {"updated": 1} and row.read_at == now and peers.read_at is None

    off = "module_disabled" if key == "notifications" else "feature_disabled"
    cycle(space, key, lambda: send(client, "post", url, {}), check, off=(404, off),
          actions=("notification.inbox_read_all",),
          probes=[hidden(lambda: send(foreign, "post", url, {}), native_staff=native)])


def test_a_notice_is_posted_and_the_switched_off_board_and_an_archived_space_refuse_it_like_an_unknown_one():
    space = live_space("fb-notice-space", MODULE_KEYS)
    other = live_space("fb-notice-other", MODULE_KEYS)
    staff = authenticated_client(make_staff(space, username="fb-notice-admin"))
    foreign = authenticated_client(make_staff(other, username="fb-notice-foreign"))
    url = reverse("admin-space-notices", args=[space.pk])
    unknown = staff.post(reverse("admin-space-notices", args=[10**9]), {"title": "x"}, format="json")
    assert (unknown.status_code, unknown.data["code"]) == (404, "not_found")
    home = staff.post(url, {"title": "Laser down"}, format="json")  # home control: the route is open for its manager
    assert home.status_code == 201 and home.data["title"] == "Laser down"
    assert AuditLog.objects.filter(makerspace=space, action="notice.posted").count() == 1
    stranger = foreign.post(url, {"title": "x"}, format="json")
    assert (stranger.status_code, stranger.data) == (unknown.status_code, unknown.data)
    audits = AuditLog.objects.count()
    space.enabled_features = [f for f in space.enabled_features if f != "notifications.notice_board"]
    space.save()
    closed = staff.post(url, {"title": "Late"}, format="json")
    assert (closed.status_code, closed.data["code"]) == (404, "feature_disabled")
    space.enabled_features = [*space.enabled_features, "notifications.notice_board"]
    space.save()
    Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())
    archived = staff.post(url, {"title": "Gone"}, format="json")
    assert (archived.status_code, archived.data) == (unknown.status_code, unknown.data)
    assert SpaceNotice.objects.filter(makerspace=space).count() == 1 and AuditLog.objects.count() == audits

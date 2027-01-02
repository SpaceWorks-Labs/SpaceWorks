import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.integrations.models_contract import NotificationEnvelope
from apps.makerspaces.models import MakerspaceMembership, MemberUnit, MembershipUnit, StaffUnitScope
from apps.notifications.models_broadcasts import MemberBroadcast
from tests.accounts.account_factories import make_staff
from tests.makerspaces.test_membership_plans import plan
from tests.notifications.test_broadcasts import world
from tests.return_helpers import authenticated_client, make_member

pytestmark = pytest.mark.django_db


def endpoint(space, name):
    return reverse(f"notifications:broadcast-{name}", kwargs={"makerspace_id": space.pk})


def test_preview_uses_the_send_audience_and_does_not_queue_or_audit(monkeypatch):
    space, manager, member = world("lim-h1-preview")
    foreign, _, _ = world("lim-h1-preview-foreign")
    opted_out = make_member("lim-h1-optout", space, membership_role="custom")
    MakerspaceMembership.objects.filter(makerspace=space, user=opted_out).update(receives_notifications=False)
    client = authenticated_client(manager)
    preview_url = endpoint(space, "recipient-preview")
    before = AuditLog.objects.count()
    preview = client.get(preview_url)
    assert (preview.status_code, preview.data) == (200, {"recipients": 1, "limit": 2000})
    assert not MemberBroadcast.objects.filter(makerspace=space).exists()
    assert not NotificationEnvelope.objects.filter(makerspace=space, source_kind="membership.broadcast").exists()
    assert AuditLog.objects.count() == before

    invalid = client.get(preview_url, {"plan_id": plan(foreign).pk})
    assert (invalid.status_code, invalid.data["plan_id"].code) == (400, "invalid")
    malformed = client.get(preview_url, {"plan_id": 0})
    assert (malformed.status_code, malformed.data["plan_id"][0].code) == (400, "min_value")
    queued = []
    monkeypatch.setattr("apps.makerspaces.notifications_p2_broadcasts.notify_broadcast",
                        lambda _, *, user_id, segment, **_more: queued.append(user_id))
    sent = client.post(endpoint(space, "create"), {"title": "Hours", "body": "The annex is open."}, format="json")
    assert (sent.status_code, sent.data.get("code"), sent.data["recipients"]) == (201, None, preview.data["recipients"])
    assert queued == [member.pk]
    audit = AuditLog.objects.get(makerspace=space, action="notification.broadcast_created")
    assert (audit.target_id, audit.meta["recipient_count"]) == (str(sent.data["broadcast"]["id"]), 1)
    history = client.get(endpoint(space, "history"))
    assert (history.status_code, history.data.get("code"), history.data["count"]) == (200, None, 1)
    assert history.data["results"] == [{**sent.data["broadcast"], "recipients": 1}]


def test_history_and_preview_check_tenant_role_and_feature():
    space, manager, _ = world("lim-h1-history")
    foreign, outsider, _ = world("lim-h1-history-foreign")
    inventory = make_staff(space, username="lim-h1-inventory", role_slug="inventory_manager", access_status="active")
    MemberBroadcast.objects.create(makerspace=foreign, created_by=outsider, title="Private", body="Other space.")
    legacy = MemberBroadcast.objects.create(makerspace=space, created_by=manager, title="Legacy", body="No audit count.")
    client = authenticated_client(manager)
    history = client.get(endpoint(space, "history"))
    assert (history.status_code, history.data.get("code"), history.data["count"]) == (200, None, 1)
    assert [(row["id"], row["recipients"]) for row in history.data["results"]] == [(legacy.pk, None)]
    for name in ("history", "recipient-preview"):
        path = endpoint(space, name)
        refused = authenticated_client(outsider).get(path)
        assert (refused.status_code, refused.data["code"]) == (404, "not_found")
        refused = authenticated_client(inventory).get(path)
        assert (refused.status_code, refused.data["code"]) == (403, "permission_denied")
    space.enabled_features = [key for key in space.enabled_features if key != "membership.broadcasts"]
    space.save(update_fields=["enabled_features"])
    for name in ("history", "recipient-preview"):
        refused = client.get(endpoint(space, name))
        assert (refused.status_code, refused.data["code"]) == (404, "feature_disabled")


def test_unit_staff_preview_and_send_only_to_members_in_scope(monkeypatch):
    space, manager, member = world("lim-h1-broadcast-unit")
    space.enabled_features = sorted(set(space.enabled_features) | {"membership.units", "membership.unit_scoped_staff"})
    space.save(update_fields=["enabled_features"])
    scoped = make_staff(space, username="lim-h1-broadcast-scoped", access_status="active")
    unit = MemberUnit.objects.create(makerspace=space, name="North", slug="north", code="N", path="/N/")
    StaffUnitScope.objects.create(makerspace=space, unit=unit,
        membership=MakerspaceMembership.staff_tracks.get(makerspace=space, user=scoped))
    MembershipUnit.objects.create(makerspace=space, unit=unit, membership=member.makerspace_memberships.get(makerspace=space))
    make_member("lim-h1-outside-unit", space, membership_role="custom")
    MemberBroadcast.objects.create(makerspace=space, created_by=manager, title="Space wide", body="Private staff copy.")
    queued = []
    monkeypatch.setattr("apps.makerspaces.notifications_p2_broadcasts.notify_broadcast",
                        lambda _, *, user_id, segment, **_more: queued.append(user_id))
    client = authenticated_client(scoped)
    preview = client.get(endpoint(space, "recipient-preview"))
    assert (preview.status_code, preview.data) == (200, {"recipients": 1, "limit": 2000})
    sent = client.post(endpoint(space, "create"), {"title": "North", "body": "North room closed."}, format="json")
    assert (sent.status_code, sent.data.get("code"), sent.data["recipients"], queued) == (201, None, 1, [member.pk])
    history = client.get(endpoint(space, "history"))
    assert (history.status_code, history.data["count"]) == (200, 1)
    assert history.data["results"][0]["id"] == sent.data["broadcast"]["id"]

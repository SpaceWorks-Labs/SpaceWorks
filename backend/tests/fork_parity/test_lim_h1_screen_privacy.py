from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.presence.display import present_rows, tv_payload
from apps.presence.here_now import here_now
from apps.presence.models import PresencePreference, PresenceSession, PresenceSettings
from tests.modules.switch_matrix_object_helpers import client_for
from tests.notifications.routes_support_cx11b_g6 import world
from tests.presence.routes_support_cx11b_g6 import member
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def route(space):
    return reverse("admin-presence-my-screen-privacy", kwargs={"makerspace_id": space.pk})


def test_staff_can_hide_their_check_in_from_screens_and_counts_without_hiding_it_from_staff():
    space, actor, client, _, foreign = world(False, staff=True)
    actor.display_name = "Screen Privacy"
    actor.save(update_fields=["display_name"])
    now = timezone.now()
    PresenceSettings.objects.create(makerspace=space, show_names=True, allow_personal_opt_out=False)
    row = PresenceSession.objects.create(account=actor, makerspace=space, started_at=now, expires_at=now + timedelta(hours=1))
    url = route(space)
    assert tv_payload(space)[0]["display_name"] == "Screen Privacy"
    assert here_now(space)["total"] == 1
    default = client.get(url)
    assert (default.status_code, default.data) == (200, {"hidden_from_screens": False})
    assert not PresencePreference.objects.filter(makerspace=space, account=actor).exists()

    denied = foreign.patch(url, {"hidden_from_screens": True}, format="json")
    assert (denied.status_code, denied.data["code"]) == (404, "not_found")
    refused = authenticated_client(member(space)).patch(url, {"hidden_from_screens": True}, format="json")
    assert (refused.status_code, refused.data["code"]) == (404, "not_found")
    invalid = client.patch(url, {"hidden_from_screens": True, "account_id": actor.pk}, format="json")
    assert (invalid.status_code, invalid.data["account_id"].code) == (400, "invalid")

    for _ in range(2):
        changed = client.patch(url, {"hidden_from_screens": True}, format="json")
        assert (changed.status_code, changed.data) == (200, {"hidden_from_screens": True})
    assert tv_payload(space) == []
    assert here_now(space) == {"audience": "public", "people": [], "others_count": 0, "total": 0}
    assert list(present_rows(space).values_list("pk", flat=True)) == [row.pk]
    current = client.get(reverse("presence-current", kwargs={"makerspace_slug": space.slug}))
    assert (current.status_code, current.data.get("code")) == (200, None)
    assert current.data["hidden_from_screens"] is True
    assert current.data["session"]["names_displayed"] is False
    assert AuditLog.objects.get(makerspace=space, actor=actor, action="presence.preference_updated").meta == {
        "hidden_from_screens": {"before": False, "after": True},
    }
    restored = client.patch(url, {"hidden_from_screens": False}, format="json")
    assert (restored.status_code, restored.data) == (200, {"hidden_from_screens": False})
    assert tv_payload(space)[0]["display_name"] == "Screen Privacy"


def test_native_staff_can_use_their_own_space_privacy():
    space, actor, _, _, _ = world(False, staff=True)
    result = client_for(actor, space, True).get(route(space))
    assert (result.status_code, result.data) == (200, {"hidden_from_screens": False})

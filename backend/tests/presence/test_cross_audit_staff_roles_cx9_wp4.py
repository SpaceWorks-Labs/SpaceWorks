"""Replace loose legacy presence-role evidence with exact bearer/native refusals."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.makerspaces.role_catalog import ROLE_CATALOG
from apps.presence.models import PresenceSession, PresenceSettings
from apps.presence.models_anthias import AnthiasPlayer
from apps.presence.models_display import DisplayScreen
from tests.fixed_roles.helpers import staff_account
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import client_for
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.notifications.test_object_switches_cx11b_p2 import personal_client
from tests.presence.routes_support_cx11b_g6 import member, seed
from tests.stage4.helpers import bearer_client

pytestmark = [pytest.mark.django_db, pytest.mark.area_presence]
OPS = [
    ("get", "admin-presence-sessions-current", {}, 200, None),
    ("post", "admin-presence-start", {"duration_minutes": 60}, 201, "presence.started"),
    ("post", "admin-presence-end", {}, 200, "presence.ended"),
    ("get", "admin-presence-privacy", {}, 200, None),
    ("patch", "admin-presence-privacy", {"show_names": False}, 200, "presence.settings_updated"),
    ("get", "admin-presence-displays", {}, 200, None),
    ("post", "admin-presence-display-link", {"name": "WP4 role screen", "panels": ["announcement"]},
     201, "presence.display_provisioned"),
    ("post", "admin-anthias-players", {"name": "WP4 role player", "host_url": "https://player.example.test"},
     201, "presence.anthias_player_added"),
]


def snapshot():
    return (list(PresenceSession.objects.order_by("pk").values()),
            list(PresenceSettings.objects.order_by("pk").values()),
            list(DisplayScreen.objects.order_by("pk").values()),
            list(AnthiasPlayer.objects.order_by("pk").values()), AuditLog.objects.count())


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("role", [row.slug for row in ROLE_CATALOG])
@pytest.mark.parametrize("op", OPS, ids=[op[1] + ":" + op[0] for op in OPS])
def test_each_builtin_role_has_exact_presence_authority_without_gps(role, native, op):
    space = live_space("wp4-presence-roles", MODULE_KEYS)
    actor = staff_account(space, "wp4-presence-actor", role)
    person = member(space)
    method, route, payload, status, action = op
    if route == "admin-presence-end":
        seed(space, person)
    else:
        PresenceSettings.objects.create(makerspace=space)
    if native:
        client = personal_client(actor, space, True) if role == "member" else client_for(actor, space, True)
    else:
        client = bearer_client(actor)
    url = reverse(route, kwargs={"makerspace_id": space.pk})
    body = dict(payload)
    if route in {"admin-presence-start", "admin-presence-end"}:
        body["account_id"] = person.pk
    before = snapshot()
    if role != "space_manager":
        with no_domain_writes():
            response = getattr(client, method)(url, body, format="json")
        # The account/surface gate refuses a Member before the staff view.
        # Other staff pass that gate; staff_space scopes out this forbidden action.
        expected = (403, "permission_denied") if role == "member" else (404, "not_found")
        assert (response.status_code, response.data["code"]) == expected, response.data
        assert snapshot() == before
        return
    audits = list(AuditLog.objects.values_list("pk", flat=True))
    response = getattr(client, method)(url, body, format="json")
    assert (response.status_code, response.data.get("code")) == (status, None), response.data
    assert list(AuditLog.objects.exclude(pk__in=audits).order_by("pk").values_list("action", flat=True)) == (
        [action] if action else [])
    if route == "admin-presence-start":
        saved = PresenceSession.objects.get(account=person, makerspace=space)
        assert (saved.account_id, saved.member_id, saved.status) == (person.pk, person.pk, "visiting")
        assert (saved.expires_at - saved.started_at).total_seconds() == 3600
        log = AuditLog.objects.get(action="presence.started", target_id=str(saved.pk))
        assert (log.actor_id, log.meta) == (actor.pk, {"status": "visiting", "staff_recorded": True})
    elif route == "admin-presence-end":
        saved = PresenceSession.objects.get(account=person, makerspace=space)
        assert (saved.ended_by_id, saved.end_reason) == (actor.pk, "staff_ended")
        assert response.data == {"active": False, "session": None,
            "personal_opt_out_allowed": True, "names_displayed": True}
    elif route == "admin-presence-display-link":
        saved = DisplayScreen.objects.get(pk=response.data["id"])
        assert (saved.makerspace_id, saved.name, saved.panels) == (space.pk, payload["name"], ["announcement"])
    elif route == "admin-anthias-players":
        saved = AnthiasPlayer.objects.get(pk=response.data["id"])
        assert (saved.makerspace_id, saved.name, saved.host_url) == (space.pk, payload["name"], payload["host_url"])
    else:
        assert response.data == ({"count": 0, "next": None, "previous": None, "results": [],
                                 "personal_opt_out_allowed": True, "names_displayed": True}
            if route == "admin-presence-sessions-current" else {"enabled": True, "displays": []}
            if route == "admin-presence-displays" else {"show_names": method != "patch", "allow_personal_opt_out": True})

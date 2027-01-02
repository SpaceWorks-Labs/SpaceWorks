"""Lane C: the chat OAuth callbacks are unreachable for the staff session they authenticate (D07 inventory, CEN-CD).

`ChatOAuthCallbackView` (apps/integrations/notification_slack_views.py:53-58) is `IsAuthenticated` and binds the signed `state` to
`request.user.pk` (`read_state(..., user_id=request.user.pk)`, :80): the Space Manager who started the installation completes it.
But `notification-{slack,mattermost,discord}-oauth` are filed as PROVIDER_ONLY (apps/accounts/route_exemptions.py:7-15), which has no
route class (`delegated_routes.ROUTE_CLASSES`) and no admitted path (`authentication._member_surface_path_allowed`,
apps/accounts/authentication.py:232-240), so `surface_policy` ends in `PermissionDenied("A delegated authority source is
required.")` (apps/accounts/surface_policy.py:277) for EVERY account session. The census session is a real Space Manager of the
space; no authority source (organization, resource grant, staff grant) can supply what the route classification lacks.

FIXED by decision 1129(a): the view no longer requires a session; it authenticates through the signed state, so a Space Manager session
reaches the view's own typed refusal of a state that is not valid (400 `proof`), not the surface policy's 403. The xfail is removed.
"""
import pytest
from django.urls import reverse

from tests.census.inv_probe_D07 import worlds
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_lane_c, pytest.mark.inv_integrations]


@pytest.mark.parametrize("channel", ["slack", "mattermost", "discord"])
def test_space_manager_session_reaches_the_chat_oauth_callback(channel, object_world):  # noqa: F811
    home, _away = worlds(object_world)
    client = object_world.clients["browser"]
    url = reverse(f"notification-{channel}-oauth", kwargs={"makerspace_id": home.space.pk})
    response = client.get(url, {"state": "d07-not-a-valid-state", "code": "d07-code"})
    detail = str(getattr(response, "data", ""))
    assert "delegated authority source" not in detail, (channel, response.status_code, detail)
    assert response.status_code == 400, (channel, response.status_code, detail)

"""Ending a session or setting a preference must not need (or create) a PresenceSettings row (decision 1085)."""
import pytest
from django.urls import reverse

from apps.presence.models import PresencePreference, PresenceSettings
from tests.notifications.routes_support_cx11b_g6 import world
from tests.presence.fence_helpers import fence

pytestmark = [pytest.mark.django_db, pytest.mark.area_presence]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("route,method,body", [
    ("presence-end", "post", {}),
    ("presence-preferences", "patch", {"hide_on_display": True}),
])
def test_space_without_settings_row_answers_no_500(route, method, body, native):
    space, owner, client, _outsider, _foreign = world(native)
    fence(space)
    PresenceSettings.objects.filter(makerspace=space).delete()
    url = reverse(route, kwargs={"makerspace_slug": space.slug})
    response = getattr(client, method)(url, body, format="json")
    assert response.status_code < 500, response.content
    assert response.status_code == 200
    assert not PresenceSettings.objects.filter(makerspace=space).exists()
    if method == "patch":
        assert PresencePreference.objects.get(makerspace=space, account=owner).hide_on_display is True

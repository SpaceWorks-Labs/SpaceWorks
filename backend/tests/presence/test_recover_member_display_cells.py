"""RECOVER-MEMBER (decision 1217): provisioning a display link while the public-display switch is off, then on.

Decision 1190(5): the switch is checked before the body is validated, so an invalid body is the same 404 as a valid one.
Nothing is written while it is off; switching it back on keeps the route working.
"""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.presence.models_display import DisplayScreen
from tests.modules.test_switch_matrix_objects_rest_support import switch
from tests.notifications.routes_support_cx11b_g6 import send, world

pytestmark = [pytest.mark.django_db, pytest.mark.area_presence]


def test_display_link_is_the_typed_404_before_validation_while_displays_are_off_and_201_once_on(settings):
    settings.PUBLIC_APP_BASE_URL = "https://rm-display.example.test"
    space, _actor, client, _stranger, _foreign = world(False, staff=True)
    url = reverse("admin-presence-display-link", kwargs={"makerspace_id": space.pk})
    original = switch(space, "presence.public_display")
    before = AuditLog.objects.count()
    for body in ({"name": "Lobby", "panels": ["announcement"]}, {"name": ""}):
        refused = send(client, "post", url, body)
        assert refused.status_code == 404 and refused.data["code"] == "not_found", body
    assert not DisplayScreen.objects.filter(makerspace=space).exists() and AuditLog.objects.count() == before
    switch(space, "presence.public_display", original=original)
    made = send(client, "post", url, {"name": "Lobby", "panels": ["announcement"]})
    assert made.status_code == 201, made.data
    assert DisplayScreen.objects.filter(makerspace=space, name="Lobby").count() == 1
    assert made.data["url"].startswith("https://rm-display.example.test/display#k=")

"""unit-scope-3 r3 F1 (decision 2297): the space's Telegram room is shared, so only whole-space staff post a test to it.

The case marked `django_db` needs PostgreSQL; the other does not.
"""
import pytest
from rest_framework.test import APIRequestFactory, force_authenticate

from tests.admin_api.unit_scope_3_support import A, ACTOR, SPACE, forbids, limits, refused, three  # noqa: F401


def test_the_telegram_test_asks_for_the_whole_space(limits, monkeypatch):
    from rest_framework.request import Request
    from rest_framework.parsers import JSONParser
    from apps.integrations import delivery_views, views
    from apps.makerspaces.guards import module_off

    monkeypatch.setattr(views, "sending_allowed", lambda: True)
    monkeypatch.setattr(delivery_views, "staff_space", lambda user, makerspace_id: SPACE)
    sent = []
    monkeypatch.setattr(views, "send_message", lambda *args: sent.append(args))

    def past_the_gate(space, module):
        raise module_off(module, "off")

    monkeypatch.setattr(views, "require_module", past_the_gate)

    def post():
        raw = APIRequestFactory().post("/", {"makerspace_id": 7, "message": "Hall B is closed"}, format="json")
        force_authenticate(raw, ACTOR)
        return views.TelegramTestAlertView.post.__wrapped__(
            views.TelegramTestAlertView(), Request(raw, parsers=[JSONParser()]))

    with pytest.raises(type(module_off("telegram", "off"))):
        post()
    limits.narrow = {A.MANAGE_MAKERSPACE}
    assert refused(post)
    assert not sent


@pytest.mark.django_db(transaction=True)
def test_a_limited_lead_writes_nothing_into_the_shared_room(monkeypatch):
    from django.urls import reverse
    from apps.audit.models import AuditLog
    from apps.integrations import views

    sent = []
    monkeypatch.setattr(views, "sending_allowed", lambda: True)
    monkeypatch.setattr(views, "send_message", lambda *args: sent.append(args) or True)
    world, lead, boss, unlimit = three("us3-telegram", modules=("telegram", "notifications"))
    body = {"makerspace_id": world.space.pk, "message": "Hall B is closed tomorrow"}
    url = reverse("telegram-test-alert")
    assert forbids(lead.post(url, body, format="json"))
    assert not sent and not AuditLog.objects.filter(action="telegram.test_sent", makerspace=world.space).exists()
    assert not forbids(boss.post(url, body, format="json"))
    unlimit()
    assert not forbids(lead.post(url, body, format="json"))

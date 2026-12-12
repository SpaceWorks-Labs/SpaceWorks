"""GAP-MEMBER2C (decisions 1169, 1174): four messaging edit routes when their module is switched off for the space.

An off switch leaves no API surface: the Space Manager of the space gets exactly 404 with the typed
`module_disabled` body, and nothing is written or audited.
"""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog

pytestmark = pytest.mark.django_db
ROUTES = (
    ("reminder-messaging-preview", "post", {"kind": "lapsed", "short_text": "Hi"}, ("notifications",), "notifications"),
    ("messaging-settings", "patch", {}, ("sms", "whatsapp"), "sms"),
    ("notification-timing-policy", "patch", {"daily_digest_default": True}, ("notifications",), "notifications"),
)


@pytest.mark.parametrize("name,method,body,off,module", ROUTES)
def test_a_switched_off_module_is_the_typed_404_and_writes_nothing(space, manager, client, name, method, body, off, module):
    space.enabled_modules = [key for key in space.enabled_modules if key not in off]
    space.save()
    client.force_authenticate(manager)
    before = AuditLog.objects.count()
    response = getattr(client, method)(reverse(name, kwargs={"makerspace_id": space.pk}), body, format="json")
    assert (response.status_code, response.data["code"], response.data["module"]) == (404, "module_disabled", module)
    assert AuditLog.objects.count() == before


def test_the_telegram_test_alert_is_the_typed_404_when_the_telegram_module_is_off(space, manager, client):
    space.enabled_modules = [key for key in space.enabled_modules if key != "telegram"]
    space.save()
    client.force_authenticate(manager)
    before = AuditLog.objects.count()
    response = client.post(reverse("telegram-test-alert"), {"makerspace_id": space.pk}, format="json")
    assert (response.status_code, response.data["code"], response.data["module"]) == (404, "module_disabled", "telegram")
    assert AuditLog.objects.count() == before

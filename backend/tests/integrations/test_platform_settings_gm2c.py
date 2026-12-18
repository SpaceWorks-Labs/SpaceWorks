"""GAP-MEMBER2C (decisions 1169, 1174): the platform push, attestation, WhatsApp, Firebase-web and sign-in-method edits.

* LIVE: each PATCH stores exactly the fields sent and audits once; the Firebase web config is accepted only for the
  project of the stored platform push credential and cleared by `null`;
* CLOSED (nothing may be written): anonymous 401, a Space Manager 403, a superadmin without a recent re-authentication
  403, and a Firebase web config for another project 400 keyed `config`; no row, no audit row.
"""
import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts.models_login_methods import PlatformLoginMethods
from apps.audit.models import AuditLog
from apps.integrations.models_push import PlatformPushSettings
from tests.notifications.test_browser_firebase_config import config, credential
from tests.r2_superadmin_local.helpers import api, manager, space, superadmin

pytestmark = pytest.mark.django_db
A = "/api/v1/admin/platform/"
EDITS = (
    ("push-settings", {"apns_team_id": "TEAM123456"}),
    ("attestation-settings", {"app_display_name": "Gm2c App"}),
    ("whatsapp-settings", {"phone_number_id": "123456"}),
    ("login-methods", {"self_registration_enabled": False}),
    ("firebase-web-settings", {"config": None}),
)


@pytest.fixture
def root():
    cache.clear()
    return superadmin("gm2c-platform-root")


def _writes():
    return AuditLog.objects.filter(action__startswith="platform.").exclude(action="platform.provider_test").count()


def test_each_platform_edit_stores_the_fields_sent_and_audits_once(root):
    client = api(root)
    pushed = client.patch(A + "push-settings", {"apns_team_id": "TEAM123456"}, format="json")
    assert pushed.status_code == 200 and pushed.json()["values"]["apns_team_id"] == "TEAM123456"
    attested = client.patch(A + "attestation-settings", {"app_display_name": "Gm2c App"}, format="json")
    assert attested.status_code == 200 and attested.json()["values"]["app_display_name"] == "Gm2c App"
    chat = client.patch(A + "whatsapp-settings", {"phone_number_id": "123456"}, format="json")
    assert chat.status_code == 200 and chat.json()["values"]["phone_number_id"] == "123456"
    methods = client.patch(A + "login-methods", {"self_registration_enabled": False}, format="json")
    assert methods.status_code == 200
    assert PlatformLoginMethods.objects.get(pk=1).self_registration_enabled is False
    assert _writes() == 4


def test_the_firebase_web_config_needs_the_push_credential_project_and_null_clears_it(root):
    row = PlatformPushSettings.objects.create(pk=1)
    row.set_fcm_service_account(credential("example-project"))
    row.save()
    client = api(root)
    mismatch = client.patch(A + "firebase-web-settings", {"config": {**config(), "project_id": "other-project"}}, format="json")
    assert mismatch.status_code == 400 and "config" in mismatch.json()
    assert PlatformPushSettings.objects.get(pk=1).firebase_web_config == {}
    saved = client.patch(A + "firebase-web-settings", {"config": config()}, format="json")
    assert (saved.status_code, saved.json()) == (200, {"configured": True, "config": config()})
    cleared = client.patch(A + "firebase-web-settings", {"config": None}, format="json")
    assert (cleared.status_code, cleared.json()) == (200, {"configured": False, "config": None})
    assert PlatformPushSettings.objects.get(pk=1).firebase_web_config == {}


@pytest.mark.parametrize("path,body", EDITS)
def test_anonymous_staff_and_a_stale_superadmin_are_refused_and_nothing_is_written(root, path, body):
    boss = manager(space("gm2c-platform-staff"))
    stale = APIClient(HTTP_HOST="localhost")
    stale.force_authenticate(user=root)
    before = _writes()
    assert APIClient(HTTP_HOST="localhost").patch(A + path, body, format="json").status_code == 401
    assert api(boss).patch(A + path, body, format="json").status_code == 403
    assert stale.patch(A + path, body, format="json").status_code == 403
    assert _writes() == before
    assert not PlatformPushSettings.objects.exists()

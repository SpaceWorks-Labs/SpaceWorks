"""GAP-MEMBER2 (decisions 1150, 1168): the platform console's IP, mobile-app and sign-in-provider routes in their closed states.

The live paths are covered by `tests/control_restructure_local/test_console_parity_api.py` and
`tests/r2_parity_followups_local/test_native_apps.py`. Here the object is gone, lifted, revoked or switched off:

* an IP rule that was deleted answers PATCH and DELETE exactly `404`, and the second delete writes no second audit row;
* an automatic block that was already lifted answers a second unblock exactly `404`;
* a native-app registration that is revoked is not revoked a second time (one `native_app.revoked` row), and an unknown
  id is `404`;
* a switched-off sign-in provider can be edited and switched back on, and an unknown id is `404`.
"""
import pytest
from django.core.cache import cache
from django.utils import timezone

from apps.accounts.models import IPAccessRule, IPAutoBlock
from apps.accounts.models_devices import NativeAppRegistration
from apps.audit.models import AuditLog
from tests.r2_superadmin_local.helpers import api, superadmin

pytestmark = pytest.mark.django_db
A = "/api/v1/admin/platform/"
DIGEST = "AB:" * 31 + "AB"
APP = {"app_id": "org.spaceworks.app", "platform": "android", "environment": "production",
       "verifier_config_key": "default", "signing_identities": [DIGEST], "status": "pending"}
PROVIDER = {"slug": "campus", "display_name": "Campus", "issuer": "https://id.example.test",
            "jwks_url": "https://id.example.test/jwks", "client_id": "spaceworks", "is_enabled": True,
            "allow_auto_link": False}
MISSING = 999999


@pytest.fixture
def root():
    cache.clear()
    return superadmin("gm2-console-root")


def test_a_deleted_ip_rule_is_404_for_patch_and_delete_and_the_second_delete_audits_nothing(root):
    client = api(root)
    rule = client.post(A + "ip-rules", {"cidr": "198.51.100.0/24", "action": "allow", "note": "Office"}, format="json").json()
    assert client.delete(A + f"ip-rules/{rule['id']}").status_code == 204
    assert client.patch(A + f"ip-rules/{rule['id']}", {"note": "x"}, format="json").status_code == 404
    assert client.delete(A + f"ip-rules/{rule['id']}").status_code == 404
    assert AuditLog.objects.filter(action="platform.ip_rule_deleted").count() == 1
    assert not IPAccessRule.objects.exists()


def test_an_unknown_ip_rule_id_is_404_for_the_superadmin(root):
    client = api(root)
    assert client.patch(A + f"ip-rules/{MISSING}", {"note": "x"}, format="json").status_code == 404
    assert client.delete(A + f"ip-rules/{MISSING}").status_code == 404


def test_lifting_an_already_lifted_automatic_block_is_404_and_audits_once(root):
    block = IPAutoBlock.objects.create(network="203.0.113.0/24", ip_key="k" * 64,
                                       blocked_until=timezone.now() + timezone.timedelta(hours=1))
    client = api(root)
    assert client.post(A + f"ip-blocks/{block.pk}/unblock").json() == {"unblocked": 1}
    assert client.post(A + f"ip-blocks/{block.pk}/unblock").status_code == 404
    assert AuditLog.objects.filter(action="auth.ip_unblocked").count() == 1


def test_a_revoked_native_app_is_not_revoked_twice_and_an_unknown_id_is_404(root):
    client = api(root)
    pk = client.post(A + "native-apps", APP, format="json").json()["id"]
    assert client.patch(A + f"native-apps/{pk}", {"status": "approved"}, format="json").status_code == 200
    assert client.patch(A + f"native-apps/{pk}", {"status": "revoked"}, format="json").status_code == 200
    again = client.patch(A + f"native-apps/{pk}", {"status": "revoked"}, format="json")
    assert again.status_code == 200 and again.json()["status"] == "revoked"
    assert AuditLog.objects.filter(action="native_app.revoked").count() == 1
    assert NativeAppRegistration.objects.get(pk=pk).status == "revoked"
    assert client.patch(A + f"native-apps/{MISSING}", {"status": "revoked"}, format="json").status_code == 404


def test_a_switched_off_provider_can_be_edited_and_switched_back_on_and_an_unknown_id_is_404(root):
    client = api(root)
    pk = client.post(A + "oidc-providers", PROVIDER, format="json").json()["id"]
    assert client.patch(A + f"oidc-providers/{pk}", {"is_enabled": False}, format="json").json()["is_enabled"] is False
    renamed = client.patch(A + f"oidc-providers/{pk}", {"display_name": "Campus ID"}, format="json")
    assert (renamed.status_code, renamed.json()["display_name"], renamed.json()["is_enabled"]) == (200, "Campus ID", False)
    assert client.patch(A + f"oidc-providers/{pk}", {"is_enabled": True}, format="json").json()["is_enabled"] is True
    assert client.patch(A + f"oidc-providers/{MISSING}", {"is_enabled": False}, format="json").status_code == 404

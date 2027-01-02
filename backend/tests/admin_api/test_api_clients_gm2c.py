"""GAP-MEMBER2C (decisions 1169, 1174): API-client delete, rotate-secret and the settings route with real objects.

* DELETE removes one client, audits once, and a second delete is the same 404 as an unknown id;
* a revoked client is a closed state: it can still be deleted, and rotating its secret keeps it revoked;
* every refused caller leaves the row untouched: anonymous 401, a plain member 403, another space's manager 404
  with the body of a missing id (foreign == missing);
* the settings route answers an archived space exactly like an unknown one, and writes no audit row.
"""
import pytest
from cryptography.fernet import Fernet
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.apiclients.models import ApiClient
from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace
from tests.accounts.account_factories import make_membership
from tests.r2_superadmin_local.helpers import api as root_api, superadmin
from tests.return_helpers import authenticated_client, make_space, make_user

pytestmark = pytest.mark.django_db
MISSING = 987654


@pytest.fixture(autouse=True)
def _key(settings):
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()


def _manager(space):
    from tests.fixed_roles.helpers import assign_builtin_roles

    user = make_user(f"mgr-{space.slug}", access_status=User.AccessStatus.ACTIVE, account_kind="staff",
                     staff_makerspace=space)
    assign_builtin_roles(user, space, "space_manager")
    return user


def _client(space, label="Gm2c ERP"):
    row, _secret = ApiClient.issue(label=label, makerspace=space, allowed_origins=["https://erp.example"],
                                   scopes=["public:read"])
    return row


def _audit(action):
    return AuditLog.objects.filter(action=action).count()


def test_delete_removes_the_client_audits_once_and_a_second_delete_is_404_with_no_second_audit():
    space = make_space("gm2c-del")
    row = _client(space)
    api = authenticated_client(_manager(space))
    assert api.delete(f"/api/v1/admin/api-clients/{row.pk}").status_code == 204
    assert not ApiClient.objects.filter(pk=row.pk).exists()
    assert api.delete(f"/api/v1/admin/api-clients/{row.pk}").status_code == 404
    assert _audit("api_client.deleted") == 1


def test_a_revoked_client_can_still_be_deleted_and_rotating_it_keeps_it_revoked():
    space = make_space("gm2c-revoked")
    revoked, other = _client(space, "Revoked"), _client(space, "Other")
    ApiClient.objects.filter(pk=revoked.pk).update(is_active=False)
    api = authenticated_client(_manager(space))
    old = ApiClient.objects.get(pk=revoked.pk).secret_encrypted
    rotated = api.post(f"/api/v1/admin/api-clients/{revoked.pk}/rotate-secret", format="json")
    assert rotated.status_code == 200 and rotated.json()["client_secret"]
    after = ApiClient.objects.get(pk=revoked.pk)
    assert after.is_active is False and after.secret_encrypted != old and after.previous_secret_encrypted == old
    assert _audit("api_client.secret_rotated") == 1
    assert api.delete(f"/api/v1/admin/api-clients/{revoked.pk}").status_code == 204
    assert not ApiClient.objects.filter(pk=revoked.pk).exists() and ApiClient.objects.filter(pk=other.pk).exists()


def _refusals(url, method):
    """Each refused caller against a real client in space A; returns (anonymous, member, foreign, missing) responses."""
    space, elsewhere = make_space("gm2c-a"), make_space("gm2c-b")
    row = _client(space)
    member = make_user("gm2c-member", access_status=User.AccessStatus.ACTIVE)
    make_membership(member, space)
    call = lambda who, pk: getattr(who, method)(url.format(pk=pk), format="json")  # noqa: E731
    out = (call(APIClient(), row.pk), call(authenticated_client(member), row.pk),
           call(authenticated_client(_manager(elsewhere)), row.pk),
           call(authenticated_client(_manager(space)), MISSING))
    return row, out


@pytest.mark.parametrize("method,url,action", [
    ("delete", "/api/v1/admin/api-clients/{pk}", "api_client.deleted"),
    ("post", "/api/v1/admin/api-clients/{pk}/rotate-secret", "api_client.secret_rotated"),
])
def test_refused_callers_change_nothing_and_a_foreign_id_is_the_same_404_as_a_missing_one(method, url, action):
    row, (anonymous, member, foreign, missing) = _refusals(url, method)
    before = ApiClient.objects.values().get(pk=row.pk)
    assert anonymous.status_code == 401
    assert member.status_code == 403
    assert (foreign.status_code, foreign.json()) == (missing.status_code, missing.json()) == (404, missing.json())
    assert ApiClient.objects.values().get(pk=row.pk) == before
    assert _audit(action) == 0


def test_the_settings_route_answers_an_archived_space_like_an_unknown_one_and_writes_nothing():
    space = make_space("gm2c-settings")
    api = root_api(superadmin("gm2c-settings-root"))
    url = "/api/v1/admin/makerspace/{}/api-settings"
    assert api.get(url.format(space.pk)).status_code == 200  # live: the same caller reads it
    Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())
    closed = api.patch(url.format(space.pk), {}, format="json")
    missing = api.patch(url.format(MISSING), {}, format="json")
    assert (closed.status_code, closed.json()) == (missing.status_code, missing.json()) == (404, missing.json())
    assert _audit("api_integration.updated") == 0

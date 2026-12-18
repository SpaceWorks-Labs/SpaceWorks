"""FLOW-MEMBER (decision 1139): the analytics database login and connection edited in each state.

The DDL seam is replaced by a recorder (as in the existing gate test), so every state asserts the exact status and
code AND what was provisioned. States: no login, login exists. A failed provisioning changes nothing.
"""
import pytest
from django.urls import reverse

from apps.analytics import provisioning
from apps.analytics.models import AnalyticsConnection
from apps.audit.models import AuditLog
from tests.analytics.test_login_gate_before_ddl import ddl  # noqa: F401
from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import authenticated_client, make_space

pytestmark = pytest.mark.django_db


def _url(space, name="admin-makerspace-analytics-login"):
    return reverse(name, args=[space.pk])


def _world(slug):
    space = make_space(slug)
    manager = staff_account(space, f"{slug}-manager", "space_manager")
    return space, manager, authenticated_client(manager)


def _row(space):
    return AnalyticsConnection.objects.get(makerspace=space)


def test_login_lifecycle_create_conflict_rotate_revoke_missing_and_recreate(ddl):  # noqa: F811
    space, _manager, client = _world("fm-an-life")
    created = client.post(_url(space), {"confirm": True}, format="json")
    assert created.status_code == 201 and created.data["password"]
    role, first_password = created.data["role"], created.data["password"]
    again = client.post(_url(space), {"confirm": True}, format="json")
    assert (again.status_code, again.data["code"]) == (409, "analytics_login_exists")
    rotated = client.post(_url(space, "admin-makerspace-analytics-login-rotate"))
    assert rotated.status_code == 200 and rotated.data["role"] == role and rotated.data["password"] != first_password
    assert _row(space).login_rotated_at is not None
    connection = client.get(_url(space, "admin-makerspace-analytics-connection"))
    assert connection.status_code == 200 and "password" not in str(connection.data)  # never returned again
    assert client.delete(_url(space)).status_code == 204
    assert _row(space).login_role == ""
    missing = client.delete(_url(space))
    assert (missing.status_code, missing.data["code"]) == (409, "analytics_login_missing")
    rotate_missing = client.post(_url(space, "admin-makerspace-analytics-login-rotate"))
    assert (rotate_missing.status_code, rotate_missing.data["code"]) == (409, "analytics_login_missing")
    assert client.post(_url(space), {"confirm": True}, format="json").status_code == 201
    actions = list(AuditLog.objects.filter(makerspace=space, action__startswith="analytics.login_")
                   .order_by("pk").values_list("action", flat=True))
    assert actions == ["analytics.login_created", "analytics.login_rotated", "analytics.login_revoked",
                       "analytics.login_created"]


def test_a_failed_provisioning_changes_nothing_and_is_a_typed_503(ddl, monkeypatch):  # noqa: F811
    space, _manager, client = _world("fm-an-fail")

    def boom(role, password, makerspace_id, using="default"):
        raise provisioning.ProvisioningFailed()

    monkeypatch.setattr(provisioning, "ensure_login", boom)
    failed = client.post(_url(space), {"confirm": True}, format="json")
    assert (failed.status_code, failed.data["code"]) == (503, "analytics_login_failed")
    assert not AnalyticsConnection.objects.filter(makerspace=space).exclude(login_role="").exists()
    assert not AuditLog.objects.filter(makerspace=space, action="analytics.login_created").exists()
    monkeypatch.setattr(provisioning, "ensure_login", lambda role, password, makerspace_id, using="default": ddl.append(role))
    assert client.post(_url(space), {"confirm": True}, format="json").status_code == 201
    role = _row(space).login_role
    monkeypatch.setattr(provisioning, "ensure_login", boom)
    rotate_failed = client.post(_url(space, "admin-makerspace-analytics-login-rotate"))
    assert (rotate_failed.status_code, rotate_failed.data["code"]) == (503, "analytics_login_failed")
    row = _row(space)
    assert row.login_role == role and row.login_rotated_at is None  # the old login is untouched


def test_connection_patch_with_and_without_a_login_validates_and_never_touches_the_login(ddl):  # noqa: F811
    space, _manager, client = _world("fm-an-conn")
    url = _url(space, "admin-makerspace-analytics-connection")
    assert client.post(_url(space), {"confirm": True}, format="json").status_code == 201
    role = _row(space).login_role
    bad_secret = client.patch(url, {"embed_secret": "short"}, format="json")
    assert bad_secret.status_code == 400 and "embed_secret" in bad_secret.data
    bad_url = client.patch(url, {"metabase_url": "javascript:alert(1)"}, format="json")
    assert bad_url.status_code == 400 and "metabase_url" in bad_url.data
    ok = client.patch(url, {"metabase_url": "https://metabase.example.org", "embed_secret": "s" * 40,
                            "dashboards": [{"id": 3, "title": "Loans"}]}, format="json")
    assert ok.status_code == 200 and "embed_secret" not in ok.data and "s" * 40 not in str(ok.data)
    assert ok.data["embed_secret_set"] is True  # only the fact that one is set, never its value
    row = _row(space)
    assert row.login_role == role and row.metabase_url == "https://metabase.example.org"
    cleared = client.patch(url, {"embed_secret": ""}, format="json")
    assert cleared.status_code == 200 and _row(space).embed_secret == ""
    assert ddl == [role]  # only the one create reached the database


def test_connection_and_login_edits_refuse_other_roles_spaces_and_anonymous_and_change_nothing(ddl):  # noqa: F811
    from rest_framework.test import APIClient
    space, _manager, _client = _world("fm-an-roles")
    reader = authenticated_client(staff_account(space, "fm-an-reader", "inventory_manager"))
    url = _url(space, "admin-makerspace-analytics-connection")
    refused = reader.patch(url, {"metabase_url": "https://x.example.org"}, format="json")
    assert (refused.status_code, refused.data["code"]) == (403, "permission_denied")
    other = make_space("fm-an-roles-other")
    outsider = authenticated_client(staff_account(other, "fm-an-outsider", "space_manager"))
    hidden = outsider.patch(url, {"metabase_url": "https://x.example.org"}, format="json")
    assert (hidden.status_code, hidden.data["code"]) == (404, "not_found")
    assert APIClient().patch(url, {"metabase_url": "https://x.example.org"}, format="json").status_code == 401
    assert APIClient().post(_url(space), {"confirm": True}, format="json").status_code == 401
    assert not AnalyticsConnection.objects.filter(makerspace=space).exclude(metabase_url="").exists()
    assert ddl == []

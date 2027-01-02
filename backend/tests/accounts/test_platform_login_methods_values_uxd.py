"""UX-D B1: the superadmin sign-in-methods read also returns the install-time MFA and Clerk switches,
read-only -- a PATCH naming them must not change them."""

import uuid

import pytest
from django.urls import reverse

from apps.accounts.models import User
from apps.accounts.models_login_methods import PlatformLoginMethods
from tests.stage4.helpers import bearer_client

pytestmark = pytest.mark.django_db


def _superadmin_client(recent=False):
    actor = User.objects.create_superuser(username=f"lm-{uuid.uuid4().hex}", password="x")
    return bearer_client(actor, recent=recent)


def test_get_returns_mfa_and_clerk_switches():
    PlatformLoginMethods.objects.update_or_create(pk=1, defaults={"mfa_enabled": False, "clerk_enabled": True})
    response = _superadmin_client().get(reverse("admin-platform-login-methods"))
    assert response.status_code == 200, response.content
    values = response.data["values"]
    assert values["mfa_enabled"] is False
    assert values["clerk_enabled"] is True
    assert "password_enabled" in values


def test_get_defaults_when_no_row_exists():
    PlatformLoginMethods.objects.all().delete()
    values = _superadmin_client().get(reverse("admin-platform-login-methods")).data["values"]
    assert values["mfa_enabled"] is True and values["clerk_enabled"] is False


def test_patch_cannot_write_the_read_only_switches():
    PlatformLoginMethods.objects.update_or_create(pk=1, defaults={"mfa_enabled": True, "clerk_enabled": False})
    response = _superadmin_client(recent=True).patch(
        reverse("admin-platform-login-methods"),
        {"mfa_enabled": False, "clerk_enabled": True, "passkeys_enabled": True}, format="json")
    assert response.status_code == 200, response.content
    row = PlatformLoginMethods.objects.get(pk=1)
    assert row.mfa_enabled is True and row.clerk_enabled is False
    assert response.data["values"]["mfa_enabled"] is True

"""Control password and social sign-in settings regressions."""

import pytest
from django.contrib import admin
from django.core.cache import cache
from django.http import Http404
from django.test import RequestFactory

from apps.accounts.admin import UserAdmin
from apps.accounts.admin_social import PlatformLoginMethodsAdmin, PlatformSocialAuthSettingsAdmin
from apps.accounts.models import User
from apps.accounts.models_login_methods import PlatformLoginMethods
from apps.accounts.models_social import PlatformSocialAuthSettings
from apps.accounts.social_csp import SOCIAL_CSP_CACHE_KEY
from tests.accounts import deletion_factories as make


def test_password_change_post_returns_not_found_for_malformed_id():
    request = RequestFactory().post("/control/accounts/user/malformed/password/")
    request.user = User(account_kind="platform", is_superuser=True, is_staff=True,
                        is_active=True, role=User.Role.SUPERADMIN)

    with pytest.raises(Http404, match="does not exist"):
        UserAdmin(User, admin.site).user_change_password(request, "malformed")


@pytest.mark.parametrize("admin_class,model", [
    (PlatformLoginMethodsAdmin, PlatformLoginMethods),
    (PlatformSocialAuthSettingsAdmin, PlatformSocialAuthSettings),
])
def test_sign_in_settings_creation_requires_platform_superuser(admin_class, model):
    request = RequestFactory().get("/control/")
    request.user = User(account_kind="member", is_staff=True, is_active=True)

    assert admin_class(model, admin.site).has_add_permission(request) is False


def test_social_credential_settings_cannot_be_deleted_from_control():
    request = RequestFactory().post("/control/")
    request.user = User(account_kind="platform", is_superuser=True, is_staff=True,
                        is_active=True, role=User.Role.SUPERADMIN)
    control = PlatformSocialAuthSettingsAdmin(PlatformSocialAuthSettings, admin.site)

    assert control.has_delete_permission(request) is False
    assert control.has_delete_permission(request, PlatformSocialAuthSettings()) is False


@pytest.mark.django_db
def test_control_social_settings_clear_csp_cache_after_commit(django_capture_on_commit_callbacks):
    request = RequestFactory().post("/control/")
    request.user = make.identity()
    control = PlatformSocialAuthSettingsAdmin(PlatformSocialAuthSettings, admin.site)
    cache.set(SOCIAL_CSP_CACHE_KEY, {"previous": True})
    try:
        with django_capture_on_commit_callbacks(execute=True):
            control.save_model(request, PlatformSocialAuthSettings(), None, True)
            assert cache.get(SOCIAL_CSP_CACHE_KEY) == {"previous": True}
        assert cache.get(SOCIAL_CSP_CACHE_KEY) is None
    finally:
        cache.delete(SOCIAL_CSP_CACHE_KEY)

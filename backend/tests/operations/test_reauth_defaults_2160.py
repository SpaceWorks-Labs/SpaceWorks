"""Decision 2160: the superadmin step-ups of line-operations-03 are ON in a real deployment."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.conf import settings as live_settings

from apps.accounts.reauthentication import RecentAuthenticationRequired
from apps.admin_api import views_platform_payments, views_platform_social, views_user_access


def test_both_step_ups_default_on():
    # The test settings load config.settings unchanged; neither variable is set in the test environment.
    assert live_settings.PLATFORM_SETTINGS_REAUTH_REQUIRED is True
    assert live_settings.ADMIN_USER_ACCESS_REAUTH_REQUIRED is True


@pytest.mark.parametrize("view_class", [views_user_access.RestrictUserView, views_user_access.ResetUserPasswordView,
                                        views_user_access.RestoreUserAccessView])
def test_user_access_refuses_without_recent_reauth_by_default(monkeypatch, view_class):
    from rest_framework.views import APIView
    monkeypatch.setattr(APIView, "initial", lambda *args, **kwargs: None)
    monkeypatch.setattr(views_user_access, "require_recent_reauth", Mock(side_effect=RecentAuthenticationRequired()))
    with pytest.raises(RecentAuthenticationRequired) as error:
        view_class().initial(SimpleNamespace(method="POST"))
    assert error.value.detail["code"] == "recent_reauth_required"


@pytest.mark.parametrize(("module", "view_class"), [
    (views_platform_payments, views_platform_payments.PlatformStripeConnectSettingsView),
    (views_platform_social, views_platform_social.PlatformSocialAuthSettingsView),
])
def test_platform_settings_patch_refuses_without_recent_reauth_by_default(monkeypatch, module, view_class):
    monkeypatch.setattr(views_platform_payments, "hosts_other_spaces", lambda: True)
    monkeypatch.setattr(module, "require_recent_reauth", Mock(side_effect=RecentAuthenticationRequired()))
    view = view_class()
    view.request = SimpleNamespace(method="PATCH")
    with pytest.raises(RecentAuthenticationRequired) as error:
        view.get_object()
    assert error.value.detail["code"] == "recent_reauth_required"

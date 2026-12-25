"""backend-B09-r8 (decision 2369): every door that changes where money goes asks for the password again."""
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.contrib import admin

from apps.accounts.reauthentication import RecentAuthenticationRequired
from apps.accounts.reauthentication_control import sensitive_control_request
from apps.admin_api import views_payment_settings as views
from apps.payments.models import MakerspacePaymentSettings, PlatformStripeConnectSettings


@pytest.mark.parametrize("model", [MakerspacePaymentSettings, PlatformStripeConnectSettings])
def test_the_control_panel_forms_ask_again(model):
    request = SimpleNamespace(POST={})
    assert sensitive_control_request(request, SimpleNamespace(model_admin=admin.site._registry[model]))


def test_starting_stripe_connect_asks_again_before_any_link_is_made():
    space = SimpleNamespace(pk=4)
    with patch.object(views, "hosts_other_spaces", return_value=True), \
            patch.object(views, "gate_local_action", return_value=space), \
            patch.object(views, "require_module"), patch.object(views, "require_space_wide"), \
            patch.object(views, "require_recent_reauth", side_effect=RecentAuthenticationRequired), \
            patch.object(views, "create_onboarding") as made, pytest.raises(RecentAuthenticationRequired):
        views.StripeConnectOnboardingView().post(SimpleNamespace(user=object()), 4)
    made.assert_not_called()

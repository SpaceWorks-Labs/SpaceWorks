import pytest
from django.utils import timezone

from apps.accounts.models import User, SecurityAlert
from apps.integrations.models import EmailLog
from tests.accounts.passkey_helpers import SoftAuthenticator
from tests.accounts.test_native_passkeys_0120 import deployment, stored, native_sign_in, BASE, RP_ID  # noqa: F401

pytestmark = pytest.mark.django_db


def test_rejected_native_passkey_does_not_queue_any_security_notice():
    user = User.objects.create_user("refused-native-notice", email="native@example.test", email_verified_at=timezone.now())
    authenticator = SoftAuthenticator(origin=BASE, rp_id=RP_ID)
    stored(user, authenticator)
    response, _ = native_sign_in(authenticator, origin="https://foreign.example.test")
    assert (response.status_code, response.data["code"]) == (400, "passkey_failed")
    assert SecurityAlert.objects.filter(user=user).count() == 0
    assert EmailLog.objects.filter(recipient=user, source_kind="accounts.security_alert").count() == 0

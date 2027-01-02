"""FLOW-MEMBER (decision 1133): MFA disable / recovery regeneration in every enrolment state, and the staff last-factor gate."""
import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.models_mfa import UserMFA
from tests.accounts.account_factories import grant_staff_role
from tests.accounts.merge_helpers import PASSWORD, client_for, person, space
from tests.accounts.mfa_helpers import _TEST_KEY, enrolled  # noqa: F401

pytestmark = pytest.mark.django_db

DISABLE = "/api/v1/auth/mfa/disable"
RECOVERY = "/api/v1/auth/mfa/recovery"


@pytest.fixture(autouse=True)
def _mfa_offered(monkeypatch):
    monkeypatch.setattr("apps.accounts.mfa_policy.mfa_login_enabled", lambda: True)


@pytest.mark.parametrize("path", [DISABLE, RECOVERY])
def test_not_enrolled_person_is_refused_403_never_500(path):
    user = person("fm-mfa-none")
    assert not UserMFA.objects.filter(user=user).exists()
    response = client_for(user).post(path, {"password": PASSWORD}, format="json")
    assert response.status_code == 403
    assert "not enrolled" in str(response.data["detail"]).lower()


@pytest.mark.parametrize("path", [DISABLE, RECOVERY])
def test_wrong_password_is_401_and_changes_nothing_when_enrolled(path):
    user = person("fm-mfa-wrong")
    row, _ = enrolled(user)
    response = client_for(user).post(path, {"password": "wrong-password"}, format="json")
    assert response.status_code == 401
    row.refresh_from_db()
    assert row.enabled_at is not None


def test_enrolled_member_can_regenerate_then_disable():
    user = person("fm-mfa-ok")
    enrolled(user)
    regenerated = client_for(user).post(RECOVERY, {"password": PASSWORD}, format="json")
    assert regenerated.status_code == 200 and len(regenerated.data["recovery_codes"]) == 10
    disabled = client_for(user).post(DISABLE, {"password": PASSWORD}, format="json")
    assert disabled.status_code == 200 and disabled.data["enabled"] is False
    assert UserMFA.objects.get(user=user).enabled_at is None


def test_staff_cannot_remove_their_last_factor():
    lab = space("fm-mfa-staff-space")
    staff = person("fm-mfa-staff")
    grant_staff_role(staff, lab, role_slug="inventory_manager")
    enrolled(staff)
    response = client_for(staff).post(DISABLE, {"password": PASSWORD}, format="json")
    assert response.status_code == 403 and str(response.data["code"]) == "last_factor"
    assert UserMFA.objects.get(user=staff).enabled_at is not None


@pytest.mark.parametrize("path", [DISABLE, RECOVERY])
def test_anonymous_is_401(path):
    assert APIClient().post(path, {"password": PASSWORD}, format="json").status_code == 401


def test_enrolled_staff_may_regenerate_recovery_codes():
    lab = space("fm-mfa-staff-regen")
    staff = person("fm-mfa-staff-regen")
    grant_staff_role(staff, lab, role_slug="inventory_manager")
    enrolled(staff)
    response = client_for(staff).post(RECOVERY, {"password": PASSWORD}, format="json")
    assert response.status_code == 200 and len(response.data["recovery_codes"]) == 10

import pytest

from apps.accounts.models import User
from tests.hardware_requests.loan_policy_helpers import setup_loan
from tests.hardware_requests.test_account_self_renewal import account_only, renew
from tests.return_helpers import make_member, make_user

pytestmark = pytest.mark.django_db


def assert_renewal_concealed(client, space, loan):
    response = renew(client, space, loan)
    missing = client.post(f"/api/v1/member/makerspaces/{space.pk}/loans/987654/renew", {}, format="json")
    assert (response.status_code, response.json()["code"]) == (404, "not_found")
    assert (response.status_code, response.content) == (missing.status_code, missing.content)


def test_restricted_non_owner_sees_missing_loan_with_both_modules_off():
    space, _, _, _, loan, _, client = setup_loan("renew-1497-modules-off")
    space.enabled_modules = sorted(set(space.enabled_modules) - {"membership", "member_accounts"})
    space.save(update_fields=["enabled_modules"])
    stranger = make_user("renew-1497-restricted", access_status=User.AccessStatus.RESTRICTED)
    client.force_authenticate(stranger)

    assert_renewal_concealed(client, space, loan)


def test_eligible_non_owner_sees_missing_loan_with_membership_on():
    space, _, _, _, loan, _, client = setup_loan("renew-1497-membership-on")
    other_member = make_member("renew-1497-other-member", space, membership_role="custom", role="requester")
    client.force_authenticate(other_member)

    assert_renewal_concealed(client, space, loan)


def test_owner_can_renew_with_account_only_renewal_enabled():
    space, _, membership, _, loan, policy, client = setup_loan("renew-1497-account-only")
    account_only(space)
    membership.delete()
    policy.account_self_renewal = True
    policy.save(update_fields=["account_self_renewal"])

    response = renew(client, space, loan)

    assert (response.status_code, response.json().get("code")) == (200, None)
    assert response.json()["renewal_count"] == 1

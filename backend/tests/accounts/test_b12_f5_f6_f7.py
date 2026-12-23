"""B12 F5-F7: app re-approval, role changes on a suspended account, cross-space claim guesses."""

import pytest
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.accounts import staff_account_services
from apps.accounts.forms_native_apps import NativeAppRegistrationForm
from apps.accounts.models import NativeAppRegistration, User
from apps.accounts.models_claim import MemberClaimCode
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.walk_in_services import create_walk_in_member
from tests.accounts.account_factories import make_staff
from tests.accounts.test_walk_in_claim_gaps import _issue, _redeem, _space, make_handout_member

pytestmark = pytest.mark.django_db


def test_reapproving_an_app_clears_the_revocation_stamp():
    row = NativeAppRegistration.objects.create(
        app_id="org.example.b12", platform="apple", environment="development", verifier_config_key="test",
        status=NativeAppRegistration.Status.REVOKED, revoked_at=timezone.now(), signing_identities=["ABCDEFGHIJ"])
    data = {"app_id": row.app_id, "platform": "apple", "environment": "development",
            "verifier_config_key": "test", "status": "approved", "signing_identities": '["ABCDEFGHIJ"]',
            "revoked_at": row.revoked_at}
    form = NativeAppRegistrationForm(data=data, instance=row)
    assert form.is_valid(), form.errors
    assert form.save().revoked_at is None


def test_change_cannot_add_roles_to_a_suspended_account():
    space = _space("b12-roles")
    manager = make_staff(space, username="b12-role-boss")
    target = make_staff(space, username="b12-role-target", role_slug="inventory_manager")
    row = MakerspaceMembership.staff_tracks.get(user=target, makerspace=space)
    User.objects.filter(pk=target.pk).update(access_status=User.AccessStatus.SUSPENDED)
    with pytest.raises(ValidationError):
        staff_account_services.change(manager, space.pk, row.pk, roles=["inventory_manager", "machine_manager"])


def test_guesses_from_another_space_never_count():
    home, other = _space("b12-home"), _space("b12-other")
    desk = make_handout_member("b12-home-desk", home)
    membership = create_walk_in_member(desk, home, display_name="Walk In")
    client = APIClient()
    client.force_authenticate(desk)
    code = _issue(client, home, membership).data["code"]
    secret = code.split("-")[-1]
    wrong = code[: -len(secret)] + ("A" if secret[0] != "A" else "B") + secret[1:]
    for _ in range(5):
        assert _redeem(other.slug, wrong).status_code == 400
    claim = MemberClaimCode.objects.get(membership=membership)
    assert claim.failed_attempts == 0 and claim.consumed_at is None
    assert _redeem(home.slug, code).status_code == 200

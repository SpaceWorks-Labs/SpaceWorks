"""An invitation linked to another account is not offered to the address's new owner (backend-B05-r2 F4)."""
import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.makerspaces import membership_services
from tests.makerspaces.test_membership_j1 import manager, member_role, space, user

pytestmark = pytest.mark.django_db(transaction=True)


def test_an_invitation_linked_to_another_account_is_neither_listed_nor_claimable():
    makerspace = space("b05-invite-owner", enabled_modules=["membership"])
    former = user("b05-former")
    row = membership_services.invite_membership(manager(makerspace), makerspace, former.email, member_role(makerspace))
    assert row.user_id == former.pk
    address = former.email
    former.email = "b05-former-moved@example.test"
    former.save(update_fields=["email"])
    newcomer = user("b05-newcomer")
    newcomer.email = address
    newcomer.save(update_fields=["email"])
    newcomer.email_verified_at = timezone.now()  # a changed address clears it
    newcomer.save(update_fields=["email_verified_at"])
    api = APIClient()
    api.force_authenticate(newcomer)
    listed = api.get("/api/v1/memberships/invitations")
    assert listed.status_code == 200 and listed.json()["invitations"] == []
    assert api.post(f"/api/v1/memberships/invitations/{row.pk}/claim", {}, format="json").status_code == 404

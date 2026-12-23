"""A moved address does not block its new owner behind another account's open request (backend-B05-r2 F5)."""
import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.makerspaces import membership_services
from apps.makerspaces.models import MembershipRequest
from tests.makerspaces.test_membership_admission_matrix import _setup
from tests.makerspaces.test_membership_j1 import user

pytestmark = pytest.mark.django_db(transaction=True)


def test_the_new_owner_of_an_address_can_apply_while_the_old_owners_request_stays_open():
    makerspace, _, former, _, _ = _setup("approval")
    membership_services.request_membership(former, makerspace)
    theirs = MembershipRequest.objects.get(makerspace=makerspace, user=former)
    address = former.email
    former.email = "b05-applicant-moved@example.test"
    former.save(update_fields=["email"])
    newcomer = user("b05-next-owner")
    newcomer.email = address
    newcomer.save(update_fields=["email"])
    newcomer.email_verified_at = timezone.now()  # a changed address clears it
    newcomer.save(update_fields=["email_verified_at"])
    assert membership_services.request_membership(newcomer, makerspace)["state"] == "requested"
    theirs.refresh_from_db()
    assert theirs.state == "requested" and theirs.invite_email == ""
    released = AuditLog.objects.filter(action="membership.request_address_released", target_id=str(theirs.pk))
    assert released.count() == 1

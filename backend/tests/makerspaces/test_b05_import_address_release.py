"""A member import invites an address a moved account's open request still carries (backend-B05-r3 F5)."""
import pytest

from apps.admin_api.bulk_import_members_apply import apply_members
from apps.audit.models import AuditLog
from apps.makerspaces import membership_services
from apps.makerspaces.models import MembershipRequest
from tests.makerspaces.l4_helpers import features_on
from tests.makerspaces.test_membership_admission_matrix import _setup

pytestmark = pytest.mark.django_db(transaction=True)

MAPPING = {"name": "Name", "email": "Email"}


@pytest.mark.parametrize("moved, status, reason", [(True, "invited", ""), (False, "record_only", "open_request_exists")])
def test_an_import_invites_only_when_the_address_has_left_the_open_request(moved, status, reason):
    makerspace, actor, holder, _, _ = _setup("approval")
    features_on(makerspace, "import")
    membership_services.request_membership(holder, makerspace)
    theirs = MembershipRequest.objects.get(makerspace=makerspace, user=holder)
    address = holder.email
    if moved:
        holder.email = "b05-holder-moved@example.test"
        holder.save(update_fields=["email"])
    _, results = apply_members(actor, makerspace, [{"Name": "Imported", "Email": address}], MAPPING)
    assert (results[0]["status"], results[0]["reason"] or "") == (status, reason)
    theirs.refresh_from_db()
    assert theirs.state == "requested" and theirs.invite_email == ("" if moved else address)
    released = AuditLog.objects.filter(action="membership.request_address_released", target_id=str(theirs.pk))
    assert released.count() == (1 if moved else 0)

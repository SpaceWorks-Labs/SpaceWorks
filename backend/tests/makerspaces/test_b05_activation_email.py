"""An e-mail match during activation claims only the person's own or unlinked rows (backend-B05 F1)."""
import pytest

from apps.audit.models import AuditLog
from apps.makerspaces import membership_services
from apps.makerspaces.membership_activation import _activate_membership
from apps.makerspaces.models import MembershipRequest
from apps.makerspaces.walk_in_services import create_walk_in_member
from tests.accounts.account_factories import make_staff
from tests.makerspaces.test_membership_admission_matrix import _setup
from tests.makerspaces.test_membership_j1 import manager, member_role, space, user

pytestmark = pytest.mark.django_db(transaction=True)


def test_activating_one_person_without_email_leaves_other_blank_email_applications_open():
    makerspace, actor, _, _, _ = _setup("approval")
    desk = make_staff(makerspace, username="b05-desk", role_slug="handover")
    first = create_walk_in_member(desk, makerspace, display_name="First walk in")
    second = create_walk_in_member(desk, makerspace, display_name="Second walk in")
    membership_services.approve_request(actor, second, member_role(makerspace))
    first.refresh_from_db()
    assert first.state == "requested" and first.decided_by_id is None
    assert not AuditLog.objects.filter(action="membership.request_activated", target_id=str(first.pk)).exists()


def test_an_email_match_never_closes_another_accounts_application():
    makerspace = space("b05-moved-address")
    actor = manager(makerspace)
    former, newcomer = user("b05-former"), user("b05-newcomer")
    theirs = MembershipRequest.objects.create(
        makerspace=makerspace, user=former, invite_email=newcomer.email.lower(), kind="request", state="requested")
    _activate_membership(actor, makerspace, newcomer, member_role(makerspace), source="open")
    theirs.refresh_from_db()
    assert theirs.state == "requested"

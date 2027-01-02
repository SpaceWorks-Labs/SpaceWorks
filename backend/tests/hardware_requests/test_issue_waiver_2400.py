"""A waiver published between the asking and the handover is asked for again at issue (decision 2400)."""
import pytest
from django.utils import timezone

from apps.hardware_requests import handover_workflow
from apps.hardware_requests.issue_blocks import issue_blocked_reason
from apps.hardware_requests.models import HardwareRequest, HardwareRequestItem
from apps.makerspaces.models import MakerspaceMembership, MakerspaceWaiver
from apps.presence.guard import WaiverAcceptanceRequired
from tests.accounts.account_factories import make_membership
from tests.hardware_requests.test_borrow_from_home_f9 import _presence_session, _space, _submit
from tests.makerspaces.test_membership_j1 import user
from tests.return_helpers import make_member, make_product

pytestmark = pytest.mark.django_db


def _accepted(tag):
    space = _space()
    borrower = user(f"issue-waiver-{tag}")
    make_membership(borrower, space)
    assert _submit(space, borrower, make_product(space, "Planned lathe")).status_code == 201
    HardwareRequest.objects.update(status="accepted")
    HardwareRequestItem.objects.update(accepted_quantity=1)  # an item nobody accepted is not handed over, so not judged
    _presence_session(borrower, space)
    return space, borrower, HardwareRequest.objects.get()


def _publish(space, version):
    MakerspaceWaiver.objects.filter(makerspace=space).update(is_active=False)
    return MakerspaceWaiver.objects.create(makerspace=space, version=version, body="Rules", is_active=True)


def _accept(space, borrower, waiver):
    MakerspaceMembership.objects.filter(makerspace=space, user=borrower).update(
        accepted_waiver=waiver, waiver_version_accepted=waiver.version, waiver_accepted_at=timezone.now())


def test_a_new_waiver_stops_the_issue_until_it_is_accepted():
    space, borrower, request = _accepted("new")
    assert issue_blocked_reason(request) == ""  # a space without a waiver has no gate
    _accept(space, borrower, _publish(space, 1))
    assert issue_blocked_reason(request) == ""
    newer = _publish(space, 2)
    assert issue_blocked_reason(request) == "waiver_missing"
    with pytest.raises(WaiverAcceptanceRequired, match="accept the current waiver"):
        handover_workflow.issue_request(None, request, 0)
    _accept(space, borrower, newer)
    assert issue_blocked_reason(request) == ""


def test_an_ended_membership_and_an_archived_item_stop_the_issue_too():
    from apps.inventory.models import InventoryProduct

    space, borrower, request = _accepted("demands")
    InventoryProduct.objects.filter(makerspace=space).update(is_archived=True)
    assert issue_blocked_reason(request) == "item_archived"
    InventoryProduct.objects.filter(makerspace=space).update(is_archived=False)
    MakerspaceMembership.objects.filter(makerspace=space, user=borrower).update(status="revoked")
    assert issue_blocked_reason(request) == "lending_rules"  # no viewer: the personal reason stays unnamed


def test_the_issue_panel_reads_the_reason_for_one_request_and_the_list_does_not_carry_it():
    from django.urls import reverse

    from tests.return_helpers import authenticated_client

    space, borrower, request = _accepted("readiness")
    MakerspaceMembership.objects.filter(makerspace=space, user=borrower).update(status="revoked")
    client = authenticated_client(make_member("readiness-manager", space))
    one = client.get(reverse("hardware_requests:request-issue", kwargs={"pk": request.pk}))
    assert one.status_code == 200 and one.data["issue_blocked_reason"] == "membership_required"
    listed = client.get(reverse("hardware_requests:accepted-requests", kwargs={"makerspace_id": space.pk}))
    assert "issue_blocked_reason" not in listed.data["results"][0]

"""Vouches that replace approval still ask the request-first form (backend-B05 F2)."""
import pytest

from apps.makerspaces import membership_join_order as join_order
from apps.makerspaces import membership_services
from apps.makerspaces.membership_admission_settings import AdmissionError, update_settings
from apps.makerspaces.membership_vouching import vouch_for_request
from apps.makerspaces.models import MakerspaceMembership
from tests.makerspaces.l4_helpers import features_on
from tests.makerspaces.test_membership_admission_matrix import _application, _setup, _voucher
from tests.makerspaces.test_membership_j1 import member_role

pytestmark = pytest.mark.django_db(transaction=True)

QUESTION = [{"id": "why", "label": "Why join?", "type": "paragraph", "options": [], "required": True}]


def test_vouches_replacing_approval_still_ask_the_request_first_form():
    makerspace, actor, applicant, _, _ = _setup("vouch", vouches_required=1, vouch_replaces_approval=True)
    features_on(makerspace, "join_order")
    update_settings(actor, makerspace, {"join_order": "request_first", "application_schema": QUESTION})
    makerspace.refresh_from_db()
    row = _application(makerspace, applicant)
    voucher, _ = _voucher(makerspace)
    vouch_for_request(voucher, row)
    row.refresh_from_db()
    assert row.state == "accepted_awaiting_form" and row.approved_at is None
    assert not MakerspaceMembership.objects.filter(makerspace=makerspace, user=applicant).exists()
    done = join_order.complete_form(applicant, row, {"why": "Make things"})
    assert done.state == "requested"
    voucher.access_status = "suspended"
    voucher.save(update_fields=["access_status"])
    with pytest.raises(AdmissionError):  # the later approval still counts the vouches
        membership_services.approve_request(actor, done, member_role(makerspace))
    voucher.access_status = "active"
    voucher.save(update_fields=["access_status"])
    assert membership_services.approve_request(actor, done, member_role(makerspace)).status == "active"

"""Vouches that replace approval still ask the request-first form, then admit (backend-B05 F2, r2 F3)."""
import pytest

from apps.makerspaces import membership_join_order as join_order
from apps.makerspaces.membership_admission_settings import update_settings
from apps.makerspaces.membership_vouching import vouch_for_request
from apps.makerspaces.models import MakerspaceMembership
from tests.makerspaces.l4_helpers import features_on
from tests.makerspaces.test_membership_admission_matrix import _application, _setup, _voucher

pytestmark = pytest.mark.django_db(transaction=True)

QUESTION = [{"id": "why", "label": "Why join?", "type": "paragraph", "options": [], "required": True}]


def _vouched_before_the_form():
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
    return makerspace, applicant, row, voucher


def test_the_completed_form_admits_an_applicant_who_already_has_the_vouches():
    makerspace, applicant, row, _ = _vouched_before_the_form()
    done = join_order.complete_form(applicant, row, {"why": "Make things"})
    assert done.status == "active"
    assert MakerspaceMembership.objects.filter(makerspace=makerspace, user=applicant, status="active").exists()


def test_a_voucher_suspended_before_the_form_leaves_the_application_awaiting_vouches():
    makerspace, applicant, row, voucher = _vouched_before_the_form()
    voucher.access_status = "suspended"
    voucher.save(update_fields=["access_status"])
    done = join_order.complete_form(applicant, row, {"why": "Make things"})
    assert done.state == "awaiting_vouches" and done.approved_at is None
    assert not MakerspaceMembership.objects.filter(makerspace=makerspace, user=applicant).exists()

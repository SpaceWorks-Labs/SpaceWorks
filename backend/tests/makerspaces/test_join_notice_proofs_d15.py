"""D15 notice proofs for the request-first join events (INTEGRATE-2): each tells exactly the right person once."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.integrations.models_contract import NotificationEnvelope
from apps.makerspaces import membership_join_hold as hold
from apps.makerspaces import membership_join_order as join_order
from apps.makerspaces import membership_services
from apps.makerspaces.membership_admission_payments import sweep_admissions
from apps.makerspaces.models import MembershipRequest
from tests.makerspaces.test_join_order_975 import apply, row_of, world
from tests.makerspaces.test_membership_j1 import member_role

pytestmark = pytest.mark.django_db(transaction=True)


def envelopes(space, event):
    return NotificationEnvelope.objects.filter(makerspace=space, event=event)


def accepted_request(space, actor, applicant):
    apply(space, applicant)
    return membership_services.approve_request(actor, row_of(space, applicant), member_role(space))


def test_accepting_a_request_first_application_tells_the_applicant_once_to_complete_the_form():
    space, actor, applicant, _ = world("request_first")
    assert envelopes(space, "accepted_awaiting_form").count() == 0
    accepted_request(space, actor, applicant)
    sent = envelopes(space, "accepted_awaiting_form")
    assert sent.count() == 1 and sent.get().recipient_id == applicant.pk


def test_the_form_reminder_goes_to_the_applicant_once():
    space, actor, applicant, _ = world("request_first")
    accepted = accepted_request(space, actor, applicant)
    MembershipRequest.objects.filter(pk=accepted.pk).update(form_due_at=timezone.now() + timedelta(hours=20))
    assert sweep_admissions().get("reminded") == 1 and sweep_admissions().get("reminded", 0) == 0
    sent = envelopes(space, "form_reminder")
    assert sent.count() == 1 and sent.get().recipient_id == applicant.pk


def test_a_hold_tells_the_applicant_and_a_refused_hold_tells_nobody():
    space, actor, applicant, _ = world("request_first")
    apply(space, applicant)
    row = row_of(space, applicant)
    with pytest.raises(Exception):
        hold.hold_request(actor, row, "  ")
    assert envelopes(space, "held").count() == 0
    hold.hold_request(actor, row, "Waiting for a reference")
    sent = envelopes(space, "held")
    assert sent.count() == 1 and sent.get().recipient_id == applicant.pk


def test_handing_the_form_back_tells_staff_and_never_the_applicant():
    space, actor, applicant, _ = world("request_first")
    accepted = accepted_request(space, actor, applicant)
    join_order.complete_form(applicant, accepted, {"why": "Make"})
    sent = envelopes(space, "form_completed")
    assert sent.count() >= 1 and applicant.pk not in set(sent.values_list("recipient_id", flat=True))

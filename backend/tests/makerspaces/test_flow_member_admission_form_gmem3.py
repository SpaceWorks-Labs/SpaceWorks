"""GAP-MEMBER3 (decisions 1150, 1169): HTTP edit-flow states of the request-first join form (`member-admission-form` PUT).

Live = accepted and waiting for the form; closed = not yet due, already completed, or overdue (each an exact code).
"""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.makerspaces import membership_services
from apps.makerspaces.models import MembershipRequest
from tests.accounts.reauth_helpers import force_recent_authenticate
from tests.makerspaces.test_join_order_975 import apply, row_of, world
from tests.makerspaces.test_membership_j1 import member_role, user
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db(transaction=True)


def _client(actor):
    client = APIClient()
    force_recent_authenticate(client, actor)
    return client


def test_the_form_is_refused_before_acceptance_taken_once_and_refused_again_once_completed():
    space, actor, applicant, _plan = world("request_first")
    apply(space, applicant)
    row = row_of(space, applicant)
    url = reverse("member-admission-form", args=[space.pk])
    early = _client(applicant).put(url, {"application_answers": {"why": "x"}}, format="json")
    assert (early.status_code, early.data["code"]) == (400, "membership_form_not_due")
    membership_services.approve_request(actor, row, member_role(space))
    missing_answer = _client(applicant).put(url, {"application_answers": {}}, format="json")
    assert missing_answer.status_code == 400
    assert MembershipRequest.objects.get(pk=row.pk).state == "accepted_awaiting_form"
    done = _client(applicant).put(url, {"application_answers": {"why": "Make things"}}, format="json")
    assert done.status_code == 200
    assert MembershipRequest.objects.get(pk=row.pk).state == "requested"
    again = _client(applicant).put(url, {"application_answers": {"why": "Changed"}}, format="json")
    assert (again.status_code, again.data["code"]) == (400, "membership_form_not_due")
    assert AuditLog.objects.filter(makerspace=space, action="membership.form_completed").count() == 1


def test_an_overdue_form_is_refused_and_a_stranger_has_no_form_to_complete():
    space, actor, applicant, _plan = world("request_first")
    apply(space, applicant)
    accepted = membership_services.approve_request(actor, row_of(space, applicant), member_role(space))
    url = reverse("member-admission-form", args=[space.pk])
    stranger = _client(user("gmem3-form-stranger")).put(url, {"application_answers": {"why": "x"}}, format="json")
    assert (stranger.status_code, stranger.data["code"]) == (404, "not_found")
    MembershipRequest.objects.filter(pk=accepted.pk).update(form_due_at=timezone.now() - timedelta(hours=1))
    late = _client(applicant).put(url, {"application_answers": {"why": "x"}}, format="json")
    assert (late.status_code, late.data["code"]) == (400, "membership_form_overdue")
    assert MembershipRequest.objects.get(pk=accepted.pk).form_completed_at is None

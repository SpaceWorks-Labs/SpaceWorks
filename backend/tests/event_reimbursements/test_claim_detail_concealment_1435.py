"""Screening sees the same claim detail refusal for hidden and missing rows."""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.event_reimbursements.claim_models import ReimbursementClaim
from tests.accounts.test_reauthentication import request as session_request
from tests.events.manual_grant_fixture import create_manual_grant
from tests.flows.sweep_tenancy_support_gmach import MISSING_INT

from .helpers import accepted

pytestmark = pytest.mark.django_db(transaction=True)


def test_screening_claim_detail_conceals_draft_and_open_claims(world):
    claim = ReimbursementClaim.objects.create(award=accepted(world), event=world.event, member=world.owner,
        effective_due_at=world.programme.claim_due_at)
    reviewer = User.objects.create_user(username="claim-screening-reviewer", account_kind="member")
    create_manual_grant(makerspace=world.space, event=world.event, user=reviewer,
        permissions=["review_reimbursements"], granted_by=world.manager)
    reviewer_session = session_request(reviewer, surface="member")
    screening = APIClient()
    screening.force_authenticate(reviewer, token=reviewer_session.auth)
    finance = APIClient()
    finance.force_authenticate(world.manager, token=world.finance.auth)

    def detail_url(claim_id):
        return reverse("admin-event-reimbursement-claim-detail", kwargs={"pk": world.event.pk, "claim_id": claim_id})

    url = detail_url(claim.pk)
    draft = screening.get(url)
    missing = screening.get(detail_url(MISSING_INT))
    finance_draft = finance.get(url)
    assert finance_draft.status_code == 200, finance_draft.data
    assert (finance_draft.json()["id"], finance_draft.json()["state"]) == (claim.pk, "draft")

    claim.state = "open"
    claim.save(update_fields=["state"])
    opened = screening.get(url)

    assert (draft.status_code, opened.status_code, missing.status_code) == (404, 404, 404)
    assert draft.json() == opened.json() == missing.json()
    assert draft.content == opened.content == missing.content
    assert missing.json()["code"] == "not_found"

"""DEEP-UX-2: travel-support request and claim queues filter by state and count every listed state."""
import pytest
from django.http import QueryDict
from rest_framework.test import force_authenticate

from apps.event_reimbursements.views_admin import ClaimListView, RequestListView
from .helpers import requested, submitted

pytestmark = pytest.mark.django_db(transaction=True)


def get(view, world, query=""):
    req = world.finance
    req.method, req.GET = "GET", QueryDict(query)
    force_authenticate(req, user=req.user, token=req.auth)
    return view.as_view()(req, pk=world.event.pk)


def test_request_queue_filters_by_state_and_counts_before_the_filter(world):
    grant = requested(world)
    waiting = get(RequestListView, world, "state=requested")
    assert waiting.status_code == 200, waiting.data
    assert [row["id"] for row in waiting.data["results"]] == [grant.pk]
    assert waiting.data["state_counts"]["requested"] == 1 and waiting.data["state_counts"]["awarded"] == 0
    awarded = get(RequestListView, world, "state=awarded,declined")
    assert awarded.data["results"] == [] and awarded.data["count"] == 0
    assert awarded.data["state_counts"]["requested"] == 1
    assert "draft" not in awarded.data["state_counts"]


def test_claim_queue_filters_by_state_and_refuses_unknown_states(world, monkeypatch):
    claim, _, _ = submitted(world, monkeypatch)
    listed = get(ClaimListView, world, "state=submitted,under_review")
    assert [row["id"] for row in listed.data["results"]] == [claim.pk]
    assert listed.data["state_counts"]["submitted"] == 1
    decided = get(ClaimListView, world, "state=approved")
    assert decided.data["count"] == 0 and decided.data["state_counts"]["submitted"] == 1
    everything = get(ClaimListView, world)
    assert everything.data["count"] == 1
    refused = get(ClaimListView, world, "state=open")
    assert refused.status_code == 400 and refused.data["code"] == "invalid_filter"

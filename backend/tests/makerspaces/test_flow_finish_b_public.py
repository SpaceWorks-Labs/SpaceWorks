"""MEMBER-FINISH-B (1221): the public join routes address a space by slug; an unknown and an archived space answer alike.

`get_public_makerspace` raises the same 404 for an unknown, archived or non-public slug (INVARIANTS: public pages), so a
foreign or archived space reveals nothing the missing one does not. The home control is a live space, which accepts the
same call, and nothing is stored for the refused ones.
"""
import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.makerspaces.models import InvitationRequest, Makerspace, MembershipRequest
from tests.makerspaces.test_membership_j2 import client_for, space, user

pytestmark = pytest.mark.django_db
LEAD = {"name": "Ada Lovelace", "email": "ada@example.test", "message": "I would love to join the electronics bench."}


@pytest.mark.parametrize("name,body,accepted", [("public-invitation-request", LEAD, 202), ("public-membership-request", {}, 201)])
def test_an_unknown_and_an_archived_space_answer_a_public_join_call_alike_and_a_live_space_accepts_it(name, body, accepted):
    live, archived = space("fb-public-live"), space("fb-public-archived")
    Makerspace.objects.filter(pk=archived.pk).update(archived_at=timezone.now())
    client = APIClient() if name == "public-invitation-request" else client_for(user("fb-public-applicant"))
    unknown = client.post(reverse(name, args=["fb-public-no-such-space"]), body, format="json")
    gone = client.post(reverse(name, args=[archived.slug]), body, format="json")
    assert (unknown.status_code, unknown.data["code"]) == (404, "not_found")
    assert (gone.status_code, gone.data) == (unknown.status_code, unknown.data)
    assert not InvitationRequest.objects.exists() and not MembershipRequest.objects.exists()
    home = client.post(reverse(name, args=[live.slug]), body, format="json")
    assert home.status_code == accepted
    assert InvitationRequest.objects.filter(makerspace=live).count() == (1 if name == "public-invitation-request" else 0)
    assert MembershipRequest.objects.filter(makerspace=live).count() == (0 if name == "public-invitation-request" else 1)

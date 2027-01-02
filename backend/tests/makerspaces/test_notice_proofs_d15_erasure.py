"""D15 notice proofs for the per-space erasure decision: approved and rejected go to the requesting member only.

Each test drives the real member and staff routes (request, approve / reject) and asserts the persisted
NotificationEnvelope rows: exact recipient, exact count, and that a refused or replayed decision adds none.
"""
import pytest
from django.urls import reverse

from apps.integrations.models_contract import NotificationEnvelope
from apps.makerspaces.models import MembershipErasureRequest
from tests.makerspaces.l4_helpers import features_on, member, space_with_manager
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications]


def _ask(membership, space):
    response = authenticated_client(membership.user).post(
        reverse("member-erasure-requests", args=[space.pk]), {"note": "Moving away"}, format="json")
    assert response.status_code == 201, response.content
    return MembershipErasureRequest.objects.get(pk=response.json()["id"])


def _rows(space, event):
    return NotificationEnvelope.objects.filter(makerspace=space, event=event)


def test_erasure_approved_tells_only_the_requesting_member_once_and_a_replayed_decision_adds_none():
    space, manager = space_with_manager("d15-er-yes")
    features_on(space, "erasure", "records")
    asker, bystander = member("d15-er-a", space), member("d15-er-b", space)
    row = _ask(asker, space)
    assert not NotificationEnvelope.objects.filter(makerspace=space, event="erasure_approved").exists()  # asking alone says nothing
    approve = reverse("admin-membership-erasure-approve", args=[row.pk])
    assert authenticated_client(manager).post(approve, {}, format="json").status_code == 200
    rows = _rows(space, "erasure_approved")
    assert rows.count() == 1
    envelope = rows.get()
    assert envelope.recipient_id == asker.user_id
    assert envelope.audience == "requester"
    assert envelope.source_kind == "membership.erasure"
    assert envelope.source_id == str(row.pk)
    assert bystander.user_id not in set(rows.values_list("recipient_id", flat=True))
    assert authenticated_client(manager).post(approve, {}, format="json").status_code == 400  # already decided
    reject = reverse("admin-membership-erasure-reject", args=[row.pk])
    assert authenticated_client(manager).post(reject, {"note": "Too late"}, format="json").status_code == 400
    assert _rows(space, "erasure_approved").count() == 1
    assert not _rows(space, "erasure_rejected").exists()


def test_erasure_rejected_tells_only_the_requesting_member_once_and_a_refused_or_withdrawn_request_adds_none():
    space, manager = space_with_manager("d15-er-no")
    features_on(space, "erasure", "records")
    asker = member("d15-er-c", space)
    row = _ask(asker, space)
    reject = reverse("admin-membership-erasure-reject", args=[row.pk])
    assert authenticated_client(manager).post(reject, {"note": ""}, format="json").status_code == 400  # a note is required
    assert not _rows(space, "erasure_rejected").exists()
    assert authenticated_client(manager).post(reject, {"note": "Open loan first"}, format="json").status_code == 200
    rows = _rows(space, "erasure_rejected")
    assert rows.count() == 1
    envelope = rows.get()
    assert envelope.recipient_id == asker.user_id
    assert envelope.audience == "requester"
    assert envelope.source_kind == "membership.erasure"
    assert envelope.source_id == str(row.pk)
    assert authenticated_client(manager).post(reject, {"note": "Again"}, format="json").status_code == 400  # replay
    assert _rows(space, "erasure_rejected").count() == 1
    second = _ask(asker, space)  # a new request is allowed after a rejection; withdrawing it is not a decision
    withdraw = reverse("member-erasure-request-withdraw", args=[space.pk, second.pk])
    assert authenticated_client(asker.user).post(withdraw).status_code == 200
    assert _rows(space, "erasure_rejected").count() == 1
    assert not _rows(space, "erasure_approved").exists()

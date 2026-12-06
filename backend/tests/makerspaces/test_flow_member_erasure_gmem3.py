"""GAP-MEMBER3 (decisions 1150, 1169): edit-flow states of the member erasure-request routes.

Live = an open request; closed = withdrawn / decided. A member can only ever address their own request: someone
else's id answers exactly like a missing one.
"""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.makerspaces.models import MembershipErasureRequest
from tests.makerspaces.l4_helpers import features_off, member
from tests.makerspaces.test_membership_erasure import _setup
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def test_an_erasure_request_is_201_one_open_at_a_time_and_a_decided_one_frees_the_slot():
    space, manager, membership = _setup("gmem3-er-open")
    client = authenticated_client(membership.user)
    url = reverse("member-erasure-requests", args=[space.pk])
    first = client.post(url, {"note": "Moving"}, format="json")
    assert first.status_code == 201
    second = client.post(url, {}, format="json")
    assert second.status_code == 400
    assert MembershipErasureRequest.objects.filter(membership=membership).count() == 1
    reject = reverse("admin-membership-erasure-reject", args=[first.json()["id"]])
    assert authenticated_client(manager).post(reject, {"note": "Open loan first"}, format="json").status_code == 200
    assert client.post(url, {}, format="json").status_code == 201
    assert AuditLog.objects.filter(makerspace=space, action="membership.erasure_requested").count() == 2


def test_withdrawing_is_200_once_and_a_second_withdraw_is_refused_without_a_second_audit_row():
    space, _manager, membership = _setup("gmem3-er-withdraw")
    client = authenticated_client(membership.user)
    row = client.post(reverse("member-erasure-requests", args=[space.pk]), {}, format="json").json()
    url = reverse("member-erasure-request-withdraw", args=[space.pk, row["id"]])
    assert client.post(url).json()["status"] == "withdrawn"
    again = client.post(url)
    assert again.status_code == 400
    assert MembershipErasureRequest.objects.get(pk=row["id"]).status == "withdrawn"
    assert AuditLog.objects.filter(makerspace=space, action="membership.erasure_withdrawn").count() == 1


def test_another_members_request_answers_exactly_like_a_missing_one_and_stays_open():
    space, _manager, membership = _setup("gmem3-er-foreign")
    other = member("gmem3-er-other", space)
    row = authenticated_client(membership.user).post(reverse("member-erasure-requests", args=[space.pk]), {}, format="json").json()
    thief = authenticated_client(other.user)
    missing = thief.post(reverse("member-erasure-request-withdraw", args=[space.pk, 999999]))
    theirs = thief.post(reverse("member-erasure-request-withdraw", args=[space.pk, row["id"]]))
    assert missing.status_code == theirs.status_code == 404 and missing.json() == theirs.json()
    assert MembershipErasureRequest.objects.get(pk=row["id"]).status == "requested"


def test_the_switch_off_refuses_a_new_request_and_a_withdraw_and_keeps_the_open_row():
    space, _manager, membership = _setup("gmem3-er-off")
    client = authenticated_client(membership.user)
    row = client.post(reverse("member-erasure-requests", args=[space.pk]), {}, format="json").json()
    features_off(space, "erasure")
    assert client.post(reverse("member-erasure-requests", args=[space.pk]), {}, format="json").status_code == 404
    assert client.post(reverse("member-erasure-request-withdraw", args=[space.pk, row["id"]])).status_code == 404
    assert MembershipErasureRequest.objects.get(pk=row["id"]).status == "requested"

"""MONEY-EVT-B section C (decision 1227): the member erasure-request POST is addressed by its space and its caller.

A member of another space has no membership here, so the route answers them exactly as it answers a space that does
not exist; the home member (the control) gets 201 on the same URL. Nothing is stored and nothing is audited for the
refused calls.
"""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.makerspaces.models import MembershipErasureRequest
from tests.makerspaces.l4_helpers import member, space_with_manager, features_on
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def test_a_member_of_another_space_gets_the_same_refusal_as_a_missing_space_and_the_home_member_gets_201():
    space, _manager = space_with_manager("meb-er-home")
    features_on(space, "erasure", "records")
    home = member("meb-er-home", space)
    other_space, _other_manager = space_with_manager("meb-er-other")
    features_on(other_space, "erasure", "records")
    outsider = member("meb-er-out", other_space)
    url = reverse("member-erasure-requests", args=[space.pk])
    missing = reverse("member-erasure-requests", args=[999999])

    foreign = authenticated_client(outsider.user).post(url, {"note": "x"}, format="json")
    absent = authenticated_client(outsider.user).post(missing, {"note": "x"}, format="json")
    assert foreign.status_code == absent.status_code == 404
    assert foreign.json() == absent.json()
    assert MembershipErasureRequest.objects.count() == 0
    assert AuditLog.objects.filter(action="membership.erasure_requested").count() == 0

    control = authenticated_client(home.user).post(url, {"note": "Moving"}, format="json")  # home control: not a 404
    assert control.status_code == 201
    assert MembershipErasureRequest.objects.filter(membership=home).count() == 1
    assert MembershipErasureRequest.objects.filter(membership=outsider).count() == 0
    assert AuditLog.objects.filter(makerspace=space, action="membership.erasure_requested").count() == 1

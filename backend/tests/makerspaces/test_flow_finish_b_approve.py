"""MEMBER-FINISH-B (1221): staff approval of a join request, each cell on a real request with exact assertions.

Live: the manager approves an open request and the applicant becomes an active member, one audit row. Closed: a request
that has already been decided is refused 400 `membership_request_terminal` and changes nothing. Roles: a plain member is
refused 403 `permission_denied` before the body is read. Tenancy: staff of another space gets byte-for-byte what a missing
request id gets.
"""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.makerspaces.models import MakerspaceMembership, MakerspaceRole, MembershipRequest
from tests.makerspaces.test_flow_member_join_lifecycle_gmem3 import _client, _open

pytestmark = pytest.mark.django_db(transaction=True)


def _approve(client, request_pk, space):
    role = MakerspaceRole.objects.get(makerspace=space, slug="member")
    return client.post(reverse("admin-membership-request-approve", args=[request_pk]), {"role_id": role.pk}, format="json")


def test_the_manager_approves_an_open_request_once_and_a_decided_request_is_refused_exactly():
    space, actor, row = _open("admission_tools")
    approved = _approve(_client(actor), row.pk, space)
    assert approved.status_code == 200, approved.data
    assert MakerspaceMembership.objects.filter(makerspace=space, user=row.user, status="active").count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="membership.application_approved").count() == 1
    again = _approve(_client(actor), row.pk, space)
    assert (again.status_code, again.data["code"]) == (400, "membership_request_terminal")
    assert MakerspaceMembership.objects.filter(makerspace=space, user=row.user).count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="membership.application_approved").count() == 1
    declined_space, declined_actor, declined = _open("admission_tools")
    MembershipRequest.objects.filter(pk=declined.pk).update(state="revoked")
    closed = _approve(_client(declined_actor), declined.pk, declined_space)
    assert (closed.status_code, closed.data["code"]) == (400, "membership_request_terminal")
    assert not MakerspaceMembership.objects.filter(makerspace=declined_space, user=declined.user).exists()


def test_a_plain_member_is_refused_and_another_spaces_staff_gets_the_missing_request_answer():
    from tests.makerspaces.l4_helpers import member

    space, actor, row = _open("admission_tools")
    other_space, other_actor, _theirs = _open("admission_tools")
    plain = member("fb-approve-plain", space).user
    before = AuditLog.objects.filter(makerspace=space).count()
    refused = _approve(_client(plain), row.pk, space)
    assert (refused.status_code, refused.data["code"]) == (403, "permission_denied")
    missing = _approve(_client(actor), 999999, space)
    foreign = _approve(_client(other_actor), row.pk, space)
    assert missing.status_code == 404
    assert (foreign.status_code, foreign.data) == (missing.status_code, missing.data)
    row.refresh_from_db()
    assert row.state == "requested" and AuditLog.objects.filter(makerspace=space).count() == before

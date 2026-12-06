"""GAP-MEMBER3 (decisions 1150, 1169): edit-flow states of the member's own membership routes.

cancel-renewal, leave, re-confirm renewal and cancel-admission act on the CALLER's own row. Live = an active member or an
open request; closed = already cancelled / already left / already closed. A caller with no such row gets exactly what an
unknown space gets (no existence oracle).
"""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.makerspaces.models import MakerspaceMembership, MembershipRequest
from tests.makerspaces.l4_helpers import member, space_with_manager
from tests.makerspaces.test_flow_member_join_lifecycle_gmem3 import _open
from tests.makerspaces.test_membership_j1 import user
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)


def _self_service(space):
    """Own-membership routes sit behind the member_accounts and membership modules and membership.self_service."""
    space.refresh_from_db()
    space.enabled_modules = sorted(set(space.enabled_modules or []) | {"member_accounts", "membership"})
    space.enabled_features = sorted(set(space.enabled_features or []) | {"membership.self_service"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    return space


def _url(name, space, *rest):
    return reverse(name, args=[space.pk, *rest])


def test_cancelling_the_renewal_is_200_once_and_a_second_cancel_keeps_the_first_stamp_and_one_audit_row():
    space, _manager = space_with_manager("gmem3-acct-cancel")
    _self_service(space)
    row = member("gmem3-acct-cancel", space)
    client = authenticated_client(row.user)
    url = _url("member-account-cancel", space)
    assert client.post(url, {"reason": "moving"}, format="json").status_code == 200
    row.refresh_from_db()
    stamp = row.renewal_cancelled_at
    assert stamp is not None
    assert client.post(url, {"reason": "again"}, format="json").status_code == 200
    row.refresh_from_db()
    assert row.renewal_cancelled_at == stamp
    assert AuditLog.objects.filter(makerspace=space, action="membership.renewal_cancelled").count() == 1


def test_leaving_is_200_once_and_a_second_leave_is_refused_without_a_second_revocation():
    space, _manager = space_with_manager("gmem3-acct-leave")
    _self_service(space)
    row = member("gmem3-acct-leave", space)
    client = authenticated_client(row.user)
    url = _url("member-account-leave", space)
    assert client.post(url, {"reason": "done"}, format="json").status_code == 200
    row.refresh_from_db()
    assert row.status == "revoked"
    revoked_at = row.revoked_at
    again = client.post(url, {"reason": "again"}, format="json")
    assert (again.status_code, again.data["code"]) == (404, "not_found")
    row.refresh_from_db()
    assert row.revoked_at == revoked_at


def test_a_caller_with_no_membership_gets_exactly_what_an_unknown_space_gets_on_every_self_service_route():
    space, _manager = space_with_manager("gmem3-acct-outsider")
    outsider = authenticated_client(user("gmem3-acct-outsider-user"))
    for verb, name, body in (("post", "member-account-cancel", {"reason": "x"}), ("post", "member-account-leave", {"reason": "x"}),
                             ("post", "member-account-renewal", {}), ("post", "member-account-renewal-photo", {})):
        real = getattr(outsider, verb)(reverse(name, args=[space.pk]), body, format="json")
        unknown = getattr(outsider, verb)(reverse(name, args=[10 ** 9]), body, format="json")
        assert real.status_code == unknown.status_code == 404, name
        assert real.data == unknown.data, name
    assert not AuditLog.objects.filter(makerspace=space, action__startswith="membership.").exists()


def test_an_applicant_cancels_their_own_request_once_and_nobody_else_can_cancel_it():
    space, _actor, row = _open()
    applicant = authenticated_client(row.user)
    url = _url("member-admission-cancel", space, row.pk)
    stranger = authenticated_client(user("gmem3-acct-stranger"))
    missing = stranger.post(_url("member-admission-cancel", space, 999999))
    theirs = stranger.post(url)
    assert missing.status_code == theirs.status_code == 404 and missing.data == theirs.data
    row.refresh_from_db()
    assert row.state == "requested"
    assert applicant.post(url).status_code == 200
    row.refresh_from_db()
    closed_state = row.state
    assert closed_state != "requested"
    again = applicant.post(url)
    row.refresh_from_db()
    assert row.state == closed_state == "canceled"
    assert (again.status_code, again.data["code"]) == (400, "membership_request_terminal")
    assert MembershipRequest.objects.filter(pk=row.pk).count() == 1

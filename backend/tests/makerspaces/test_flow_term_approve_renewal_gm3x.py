"""GAP-MEMBER3B (1150, 1169): the HTTP lifecycle of `admin-membership-term-approve-renewal` with exact statuses."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.makerspaces.models import MembershipTerm
from tests.makerspaces.test_renewal_conditions_960 import renewing
from tests.return_helpers import authenticated_client, make_member, make_space
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db(transaction=True)


def _url(term_pk):
    return reverse("admin-membership-term-approve-renewal", args=[term_pk])


def test_approval_is_200_once_and_a_second_approval_keeps_the_first_stamp_and_one_audit_row():
    _, manager, _, _, term = renewing("gm3x-appr-a", renewal_requires_approval=True)
    first = authenticated_client(manager).post(_url(term.pk))
    assert first.status_code == 200, first.content
    term.refresh_from_db()
    stamp = term.renewal_approved_at
    assert stamp is not None
    second = authenticated_client(manager).post(_url(term.pk))
    assert second.status_code == 200, second.content
    term.refresh_from_db()
    assert term.renewal_approved_at == stamp
    assert AuditLog.objects.filter(action="membership.renewal_approved", actor=manager).count() == 1


def test_a_plan_that_does_not_ask_and_a_cancelled_term_are_refused_400_and_stay_unstamped():
    _, manager, _, _, plain = renewing("gm3x-appr-b")
    refused = authenticated_client(manager).post(_url(plain.pk))
    assert refused.status_code == 400, refused.content
    _, manager2, _, _, held = renewing("gm3x-appr-c", renewal_requires_approval=True)
    MembershipTerm.objects.filter(pk=held.pk).update(status="cancelled")
    closed = authenticated_client(manager2).post(_url(held.pk))
    assert closed.status_code == 400, closed.content
    for term in (plain, held):
        term.refresh_from_db()
        assert term.renewal_approved_at is None
    assert not AuditLog.objects.filter(action="membership.renewal_approved").exists()


def test_a_plain_member_a_stranger_and_an_unknown_term_are_all_the_same_404_and_nothing_is_stamped():
    _, _, membership, _, term = renewing("gm3x-appr-d", renewal_requires_approval=True)
    member_user = membership.user
    other_manager = make_member("gm3x-appr-other", make_space("gm3x-appr-other-space"))
    for actor in (member_user, other_manager):
        response = authenticated_client(actor).post(_url(term.pk))
        assert response.status_code == 404, (actor.username, response.content)
    ghost = authenticated_client(other_manager).post(_url(10**9))
    assert ghost.status_code == 404
    term.refresh_from_db()
    assert term.renewal_approved_at is None
    assert not AuditLog.objects.filter(action="membership.renewal_approved").exists()


def test_anonymous_gets_401():
    _, _, _, _, term = renewing("gm3x-appr-e", renewal_requires_approval=True)
    assert APIClient(HTTP_HOST="localhost").post(_url(term.pk)).status_code == 401

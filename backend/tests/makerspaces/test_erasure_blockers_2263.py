"""Decision 2263b: a per-space erasure waits until nothing is open at that space."""
from collections import Counter
from types import SimpleNamespace

import pytest
from django.urls import reverse

from apps.accounts import account_deletion_blockers as rules
from apps.makerspaces.models import MembershipErasureRequest
from tests.accounts import deletion_factories as make
from tests.makerspaces.l4_helpers import features_on, member, space_with_manager
from tests.return_helpers import authenticated_client


def test_only_this_space_counts_and_a_merged_shell_counts_for_its_person(monkeypatch):
    asha, bo = SimpleNamespace(pk=1), SimpleNamespace(pk=2)
    monkeypatch.setattr("apps.accounts.staff_identity.actor_ids_for", lambda user: {1, 11} if user is asha else {2})
    seen = []

    def open_obligations(ids, now):
        seen.append(ids)
        return Counter({("active_loans", 7, 1): 1, ("active_loans", 7, 11): 2, ("unpaid_charges", 8, 1): 4,
                        ("unpaid_charges", 7, 11): 1})

    monkeypatch.setattr(rules, "open_obligations", open_obligations)
    assert rules.obligations_in_space([asha, bo], 7) == {
        1: [{"code": "unpaid_charges", "count": 1}, {"code": "active_loans", "count": 3}], 2: []}
    assert seen == [[1, 2, 11]]  # one pass for the whole page


def test_no_people_means_no_queries(monkeypatch):
    monkeypatch.setattr(rules, "open_obligations", lambda *args: pytest.fail("queried for nobody"))
    assert rules.obligations_in_space([], 7) == {}


def _asked(slug):
    space, manager = space_with_manager(slug)
    features_on(space, "erasure", "records")
    membership = member(slug, space)
    row = MembershipErasureRequest.objects.create(makerspace=space, membership=membership)
    return space, authenticated_client(manager), membership, row


@pytest.mark.django_db
def test_approval_waits_for_loans_and_money_at_this_space_only():
    space, client, membership, row = _asked("er-blocked")
    elsewhere = make.space()
    make.request(membership.user, elsewhere, "issued")
    make.payment(membership.user, elsewhere)
    queue, approve = (reverse("admin-membership-erasure-requests", args=[space.pk]),
                      reverse("admin-membership-erasure-approve", args=[row.pk]))
    assert client.get(queue).json()["results"][0]["blockers"] == []
    loan = make.request(membership.user, space, "issued")
    charge = make.payment(membership.user, space)
    expected = [{"code": "unpaid_charges", "count": 1}, {"code": "active_loans", "count": 1}]
    assert client.get(queue).json()["results"][0]["blockers"] == expected
    refused = client.post(approve, {}, format="json")
    assert refused.status_code == 409, refused.content
    assert (refused.json()["code"], refused.json()["blockers"]) == ("erasure_blocked", expected)
    membership.refresh_from_db()
    row.refresh_from_db()
    assert (membership.status, row.status) == ("active", "requested")
    type(loan).objects.filter(pk=loan.pk).delete()
    type(charge).objects.filter(pk=charge.pk).update(status="paid")  # settled: a charge is never deleted
    done = client.post(approve, {}, format="json")
    assert done.status_code == 200, done.content
    assert done.json()["blockers"] == []


@pytest.mark.django_db
def test_a_rejection_never_waits():
    space, client, membership, row = _asked("er-blocked-reject")
    make.request(membership.user, space, "issued")
    answer = client.post(reverse("admin-membership-erasure-reject", args=[row.pk]), {"note": "Return the drill first"},
                         format="json")
    assert answer.status_code == 200, answer.content

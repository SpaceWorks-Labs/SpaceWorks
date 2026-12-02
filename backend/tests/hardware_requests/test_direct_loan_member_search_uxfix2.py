"""UX-PRO-FIX-2 R1: the desk searches borrowers on the server, and one handout has a stable link.

The borrower list is paginated at the deployment page size, so a browser-side search could
never reach a member past the first page. `q`, `user_id`, `membership_id` and `walk_in` narrow
the tenant-scoped list and never widen it; `id` on the handout list opens one loan. A malformed id
matches nothing rather than erroring, so a stale link shows an empty result.
"""
import pytest
from django.urls import reverse

from apps.hardware_requests.direct_loan_workflow import issue_direct_loan
from apps.makerspaces import guest_pass_issue
from apps.makerspaces.models import MakerspaceMembership
from tests.account_split.p1_helpers import staff
from tests.accounts.account_factories import make_membership
from tests.hardware_requests.handout_support_cx11b_g4 import handout_world
from tests.makerspaces.test_guest_passes import _space as pass_space
from tests.makerspaces.test_membership_j1 import user
from tests.stage4.helpers import bearer_client

pytestmark = pytest.mark.django_db(transaction=True)


def _world(slug):
    space = pass_space(slug)
    space.enabled_features = sorted(set(space.enabled_features) | {"inventory.self_checkout"})
    space.save(update_fields=["enabled_features"])
    manager, _ = staff(space, f"{slug}-manager", role="space_manager")
    return space, manager


def _members(client, space, **params):
    response = client.get(reverse("hardware_requests:direct-loan-members", args=[space.pk]), params)
    assert response.status_code == 200, response.data
    return [row["user_id"] for row in response.data["results"]]


def test_q_reaches_a_borrower_past_the_first_page_and_only_in_this_space():
    space, manager = _world("dlq-space")
    other, _ = _world("dlq-other")
    members = [user(f"dlq-person-{index:02d}") for index in range(30)]
    for person in members:
        make_membership(person, space)
    late = members[-1]
    late.display_name = "Zelda Quartermain"
    late.save(update_fields=["display_name"])
    outsider = user("dlq-outsider")
    outsider.display_name = "Zelda Elsewhere"
    outsider.save(update_fields=["display_name"])
    make_membership(outsider, other)
    client = bearer_client(manager)

    assert late.pk not in _members(client, space)  # page 1 of an unfiltered list stops at the page size
    assert _members(client, space, q="quarter") == [late.pk]
    assert _members(client, space, search="QUARTERMAIN") == [late.pk]  # alias, case-insensitive
    assert _members(client, space, q="zelda") == [late.pk]  # the other space's Zelda is never listed
    assert _members(client, space, q=late.email.split("@")[0]) == [late.pk]
    assert _members(client, space, user_id=late.pk) == [late.pk]
    assert _members(client, space, user_id=outsider.pk) == []


def test_membership_walk_in_and_guest_filters_narrow_and_reject_bad_ids():
    space, manager = _world("dlq-filters")
    member = user("dlq-member")
    membership = make_membership(member, space)
    walk_in_user = user("dlq-counter-visitor")
    walk_in_user.is_walk_in = True
    walk_in_user.save(update_fields=["is_walk_in"])
    walk_in = make_membership(walk_in_user, space)
    holder = user("dlq-guest-holder")
    guest_pass_issue.issue_staff_pass(manager, space, holder)
    client = bearer_client(manager)

    assert _members(client, space, membership_id=membership.pk) == [member.pk]
    foreign = MakerspaceMembership.objects.exclude(makerspace=space).first()
    if foreign is not None:
        assert _members(client, space, membership_id=foreign.pk) == []
    assert _members(client, space, walk_in="true") == [walk_in.user_id]
    assert _members(client, space, q="guest-holder") == [holder.pk]
    assert holder.pk not in _members(client, space, membership_id=membership.pk)
    assert _members(client, space, user_id="x") == []
    assert _members(client, space, membership_id="99999999999") == []


def test_handout_list_id_opens_one_loan_and_rejects_bad_ids(monkeypatch):
    space, client, actor, product, issue, _returned = handout_world(False, monkeypatch)
    loan = issue_direct_loan(space, actor, borrower=actor, evidence_id=issue.pk, remark="Issued complete",
                             qr_payloads=[], items=[{"product_id": product.pk, "quantity": 1}])
    url = reverse("hardware_requests:direct-loans", kwargs={"makerspace_id": space.pk})
    one = client.get(url, {"id": loan.pk})
    assert one.status_code == 200, one.data
    assert [row["id"] for row in one.data["results"]] == [loan.pk]
    assert client.get(url, {"id": loan.pk + 1000}).data["results"] == []
    assert client.get(url, {"id": "nope"}).data["results"] == []

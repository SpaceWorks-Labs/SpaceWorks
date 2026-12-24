"""DEEP-UX-3: person filters on staff money and membership queues, and who the member 360 is about.

Every filter here NARROWS an already-scoped list; none may widen what the viewer sees.
"""
import pytest
from django.urls import reverse

from apps.accounts.models import User
from apps.makerspaces.models import MakerspaceRole, MembershipRequest
from apps.payments.models import Payment
from tests.accounts.account_factories import make_membership
from tests.fixed_roles.helpers import staff_account
from tests.payments.recon_f_helpers import pending_charge
from tests.return_helpers import authenticated_client, make_space

pytestmark = pytest.mark.django_db


def _other_charge(space, staff, username, label):
    other = User.objects.create_user(username=username, email=f"{username}@example.test",
                                     access_status=User.AccessStatus.ACTIVE)
    return Payment.objects.bulk_create([Payment(
        makerspace=space, member=other, created_by=staff, subject_type=Payment.SubjectType.LOAN_DEPOSIT,
        subject_id=999, subject_label=label, amount="5.00", currency="usd", provider="stripe")])[0]


def _ids(client, name, space, **params):
    response = client.get(reverse(name, args=[space.pk]), params)
    assert response.status_code == 200, response.content
    return {row["id"] for row in response.json()["results"]}


def test_payment_ledger_narrows_to_one_member_and_searches():
    space, staff, mine = pending_charge("dux3-pay")
    theirs = _other_charge(space, staff, "dux3-zed", "Laser deposit")
    client = authenticated_client(staff_account(space, "dux3-pay-sm", "space_manager"))
    assert _ids(client, "payment-reconciliation-list", space, member=mine.member_id) == {mine.pk}
    assert _ids(client, "payment-reconciliation-list", space, q="dux3-zed") == {theirs.pk}
    assert _ids(client, "payment-reconciliation-list", space, q="laser") == {theirs.pk}
    assert _ids(client, "payment-reconciliation-list", space, q=f"#{mine.pk}") == {mine.pk}
    bad = client.get(reverse("payment-reconciliation-list", args=[space.pk]), {"member": "abc"})
    assert bad.status_code == 400 and b"member" in bad.content


def test_one_charge_is_found_by_id_on_both_lists_and_never_outside_the_viewers_scope():
    """screens-01b F6: a link to one payment reaches it wherever it falls in the pages."""
    space, staff, mine = pending_charge("s01b-id")
    other_space, _staff, foreign = pending_charge("s01b-id-other")
    _other_charge(space, staff, "s01b-id-zed", "Laser deposit")
    client = authenticated_client(staff_account(space, "s01b-id-sm", "space_manager"))
    for name in ("payment-reconciliation-list", "payment-area-queue"):
        assert _ids(client, name, space, id=mine.pk) == {mine.pk}
        assert _ids(client, name, space, id=foreign.pk) == set()
        bad = client.get(reverse(name, args=[space.pk]), {"id": "abc"})
        assert bad.status_code == 400 and b"id" in bad.content


def test_area_queue_person_filter_never_widens_the_owner_scope():
    space, staff, loan = pending_charge("dux3-aq")
    event_charge = Payment.objects.bulk_create([Payment(
        makerspace=space, member=loan.member, created_by=staff, subject_type=Payment.SubjectType.EVENT_ORDER,
        subject_id=901, subject_label="Workshop", amount="5.00", currency="usd", provider="stripe")])[0]
    inventory = authenticated_client(staff_account(space, "dux3-aq-inv", "inventory_manager"))
    # Same member owes both, but the Inventory Manager owns only the loan charge.
    assert _ids(inventory, "payment-area-queue", space, member=loan.member_id) == {loan.pk}
    assert event_charge.pk not in _ids(inventory, "payment-area-queue", space, q="Workshop")


def _request_world():
    space = make_space("dux3-req")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"membership", "member_accounts"})
    space.save(update_fields=["enabled_modules"])
    role = MakerspaceRole.objects.get(makerspace=space, slug="member")
    alice = User.objects.create_user(username="dux3-alice", email="alice@example.test", first_name="Alice",
                                     access_status=User.AccessStatus.ACTIVE)
    asked = MembershipRequest.objects.create(makerspace=space, user=alice, kind="request", state="requested",
                                             assigned_role=role)
    invited = MembershipRequest.objects.create(makerspace=space, invite_email="bob@example.test",
                                               kind="invitation", state="invited", assigned_role=role)
    return space, asked, invited


def _request_ids(client, space, **params):
    response = client.get(reverse("admin-membership-requests"), {"makerspace_id": space.pk, **params})
    assert response.status_code == 200, response.content
    return {row["id"] for row in response.json()["results"]}


def test_membership_request_queue_searches_applicant_and_invited_email_and_selects_by_id():
    space, asked, invited = _request_world()
    client = authenticated_client(staff_account(space, "dux3-req-sm", "space_manager"))
    assert _request_ids(client, space, q="alice") == {asked.pk}
    assert _request_ids(client, space, q="bob@") == {invited.pk}
    assert _request_ids(client, space, id=invited.pk) == {invited.pk}
    other = make_space("dux3-req-other")
    foreign = MembershipRequest.objects.create(makerspace=other, invite_email="eve@example.test",
                                               kind="invitation", state="invited",
                                               assigned_role=MakerspaceRole.objects.get(makerspace=other, slug="member"))
    assert _request_ids(client, space, id=foreign.pk) == set()


def test_member_360_names_the_person_and_keeps_contact_detail_for_member_admins():
    space, staff, charge = pending_charge("dux3-360")
    member = charge.member
    member.display_name = "Dana Maker"
    member.save(update_fields=["display_name"])
    membership = make_membership(member, space)
    url = reverse("admin-member-activity", args=[space.pk, member.pk])
    admin = authenticated_client(staff_account(space, "dux3-360-sm", "space_manager")).get(url).json()["person"]
    assert admin["display_name"] == "Dana Maker" and admin["email"] == member.email
    assert admin["membership"]["id"] == membership.pk and admin["membership"]["roles"] == [membership.assigned_role.name]
    inventory = authenticated_client(staff_account(space, "dux3-360-inv", "inventory_manager")).get(url).json()["person"]
    assert inventory["display_name"] == "Dana Maker"
    assert "email" not in inventory and "roles" not in inventory["membership"]


def test_ledger_and_area_queue_rows_name_their_payer():
    space, staff, charge = pending_charge("dux3-payer")
    charge.member.display_name = "Pat Payer"
    charge.member.save(update_fields=["display_name"])
    for client, name in ((authenticated_client(staff_account(space, "dux3-payer-sm", "space_manager")), "payment-reconciliation-list"),
                         (authenticated_client(staff_account(space, "dux3-payer-inv", "inventory_manager")), "payment-area-queue")):
        rows = client.get(reverse(name, args=[space.pk])).json()["results"]
        assert [(row["member_id"], row["member_name"]) for row in rows] == [(charge.member_id, "Pat Payer")]


def test_guest_pass_desk_selects_one_pass_by_id_within_the_space():
    from tests.makerspaces.guest_invite_help import known_here
    from tests.makerspaces.l4_helpers import space_with_manager
    from tests.makerspaces.test_guest_pass_api import _on
    from tests.makerspaces.test_membership_j1 import user

    space, manager = space_with_manager("dux3-gp")
    _on(space)
    client = authenticated_client(manager)
    url = reverse("admin-guest-passes", args=[space.pk])
    first = client.post(url, {"holder_email": known_here(space, user("dux3-g1")).email}, format="json").json()
    client.post(url, {"holder_email": known_here(space, user("dux3-g2")).email}, format="json")
    assert [row["id"] for row in client.get(url, {"id": first["id"]}).json()["results"]] == [first["id"]]

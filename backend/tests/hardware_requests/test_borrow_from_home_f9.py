"""persona-fx-borrowers F9 (decision 2132): a member plans a loan from home while the space uses check-in.

Submission admits with `planning=True`: membership, waiver, current term and minor checks stay; only the open
check-in session is not asked for. Taking the item (handout, self-checkout) still needs presence.
"""

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.makerspaces.models import MakerspaceMembership
from tests.accounts.account_factories import make_membership
from tests.makerspaces.test_membership_j1 import user
from tests.return_helpers import make_product, make_space

pytestmark = pytest.mark.django_db


def _space():
    space = make_space("borrow-from-home")
    space.enabled_modules = sorted(set(space.enabled_modules or []) | {
        "request_workflow", "public_inventory", "membership", "member_accounts", "presence"})
    space.enabled_features = sorted(set(space.enabled_features or []) | {"loans.enabled"})
    space.public_site_enabled = space.public_inventory_enabled = True
    space.save(update_fields=["enabled_modules", "enabled_features", "public_site_enabled", "public_inventory_enabled"])
    return space


def _submit(space, borrower, product):
    client = APIClient()
    client.force_authenticate(borrower)
    return client.post(reverse("hardware_requests:request-submit", args=[space.slug]),
                       {"items": [{"product_id": product.pk, "quantity": 1}]}, format="json")


def test_a_member_who_is_not_checked_in_can_still_ask_to_borrow():
    space = _space()
    borrower = user("borrow-from-home-member")
    make_membership(borrower, space)
    response = _submit(space, borrower, make_product(space, "Planned drill"))
    assert response.status_code == 201, response.data


def test_a_lapsed_member_is_still_refused():
    space = _space()
    borrower = user("borrow-from-home-lapsed")
    make_membership(borrower, space)
    MakerspaceMembership.objects.filter(user=borrower, makerspace=space).update(status="revoked")
    response = _submit(space, borrower, make_product(space, "Refused drill"))
    assert response.status_code in (403, 404), response.data


def _presence_session(borrower, space):
    from datetime import timedelta

    from django.utils import timezone

    from apps.presence.models import PresenceSession
    now = timezone.now()
    return PresenceSession.objects.create(makerspace=space, member=borrower, account=borrower,
                                          started_at=now, expires_at=now + timedelta(hours=1))


def test_the_reviewed_issue_waits_for_the_borrower_to_check_in():
    from apps.hardware_requests.issue_blocks import issue_blocked_reason
    from apps.hardware_requests.models import HardwareRequest

    space = _space()
    borrower = user("borrow-from-home-issue")
    make_membership(borrower, space)
    assert _submit(space, borrower, make_product(space, "Planned saw")).status_code == 201
    HardwareRequest.objects.update(status="accepted")
    request = HardwareRequest.objects.get()
    assert issue_blocked_reason(request) == "not_checked_in"
    _presence_session(borrower, space)
    assert issue_blocked_reason(request) == ""


def test_self_checkout_without_a_check_in_is_still_refused():
    from apps.hardware_requests import guest_lending
    from apps.presence.guard import PresenceRequired

    space = _space()
    borrower = user("borrow-from-home-self")
    make_membership(borrower, space)
    with pytest.raises(PresenceRequired):
        guest_lending.admit_self_checkout(space, borrower, taking=True)
    _presence_session(borrower, space)
    guest_lending.admit_self_checkout(space, borrower, taking=True)

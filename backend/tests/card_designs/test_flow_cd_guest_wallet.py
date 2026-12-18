"""EVT-GAP-CD: role families and tenancy of `member-guest-pass-wallet` (holder-only; the happy path and the revoked state
are proven in tests/l3_local/test_guest_pass_wallet_223.py)."""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from tests.l3_local.test_guest_pass_wallet_223 import _setup, _url
from tests.makerspaces.test_membership_j1 import user
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)


def test_only_the_holder_gets_a_wallet_link_and_everyone_else_sees_the_same_404():
    makerspace, manager, holder, row = _setup("gwf-roles")
    stranger = user("gwf-stranger")
    for actor in (stranger, manager):  # even the space manager is not the holder
        answer = authenticated_client(actor).post(_url(makerspace, row, "google"))
        assert (answer.status_code, answer.json()["code"]) == (404, "not_found")
    stranger_answer = authenticated_client(stranger).post(_url(makerspace, row, "google"))
    missing = authenticated_client(stranger).post(reverse("member-guest-pass-wallet", args=[makerspace.pk, 2147483647, "google"]))
    assert (stranger_answer.status_code, stranger_answer.json()["code"]) == (404, "not_found")
    assert missing.status_code == 404 and missing.json() == stranger_answer.json()
    anonymous = APIClient().post(_url(makerspace, row, "google"))
    assert (anonymous.status_code, anonymous.json()["code"]) == (401, "not_authenticated")
    assert authenticated_client(holder).post(_url(makerspace, row, "google")).status_code == 201

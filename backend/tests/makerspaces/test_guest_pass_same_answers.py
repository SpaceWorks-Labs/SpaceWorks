"""aud-security-3-r2 F4 (decision 2278): the list, the limit and a reused id never tell whether an address has an account."""
import json

import pytest
from django.core.cache import caches
from django.db import transaction
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.makerspaces.guest_pass_invites import invite_key
from apps.makerspaces.guest_pass_issue import _concurrent_guests
from apps.makerspaces.models import GuestPass, GuestPassPolicy
from django.utils import timezone
from tests.makerspaces.guest_invite_help import settle_invites
from tests.makerspaces.test_guest_pass_api import _member, _on
from tests.makerspaces.test_membership_j1 import user
from tests.return_helpers import authenticated_client, make_space

pytestmark = pytest.mark.django_db
KINDS = ["known", "unknown", "ineligible"]


@pytest.fixture
def world():
    for name in caches.settings:
        caches[name].clear()
    space = _on(make_space("same-answers"))
    GuestPassPolicy.objects.filter(makerspace=space).update(max_concurrent_guests_per_sponsor=1)
    sponsor = _member(space, "same-sponsor")
    addresses = {"known": user("same-known").email, "unknown": "nobody@example.test",
                 "ineligible": _member(space, "same-already-member").email}
    return space, sponsor, addresses


def _invite(space, sponsor, email, **extra):
    answer = authenticated_client(sponsor).post(
        reverse("member-sponsored-guests", args=[space.pk]), {"email": email, **extra}, format="json")
    settle_invites()
    return answer.status_code, answer.json()


@pytest.mark.parametrize("kind", KINDS)
def test_every_address_uses_one_place_and_none_is_listed(world, kind):
    space, sponsor, addresses = world
    assert _invite(space, sponsor, addresses[kind])[0] == 202
    assert authenticated_client(sponsor).get(reverse("member-sponsored-guests", args=[space.pk])).json() == []
    assert _concurrent_guests(sponsor, space, timezone.now()) == 1
    status, body = _invite(space, sponsor, "another@example.test")
    assert (status, body["code"]) == (400, "sponsor_limit")


@pytest.mark.parametrize("first", KINDS)
@pytest.mark.parametrize("second", KINDS)
def test_a_reused_operation_id_answers_by_the_address_alone(world, first, second):
    space, sponsor, addresses = world
    assert _invite(space, sponsor, addresses[first], operation_id="op-1")[0] == 202
    status, body = _invite(space, sponsor, addresses[second], operation_id="op-1")
    assert (status, body.get("code")) == ((202, None) if first == second else (409, "operation_id_reused"))


def test_a_withdrawn_visible_guest_gives_the_place_back(world):
    space, sponsor, addresses = world
    _invite(space, sponsor, addresses["known"])
    passes = GuestPass.objects.filter(makerspace=space)
    with transaction.atomic():  # a closed pass never changes again, so each ending starts from the same open one
        passes.update(status="revoked")
        assert _concurrent_guests(sponsor, space, timezone.now()) == 1  # nobody saw this guest: no hint
        transaction.set_rollback(True)
    passes.update(status="converted")
    assert _concurrent_guests(sponsor, space, timezone.now()) == 0


def test_the_record_holds_a_fingerprint_and_never_the_address(world):
    space, sponsor, addresses = world
    _invite(space, sponsor, addresses["unknown"])
    row = AuditLog.objects.get(makerspace=space, action="membership.guest_invited")
    assert row.meta["invite_key"] == invite_key(space, " NOBODY@example.test ")
    assert "nobody" not in json.dumps(row.meta).lower()

"""Round 7: a member bringing a guest, replayed under one operation_id.

views_guest_passes.SponsoredGuestsView answers 202 with one generic text either
way; guest_pass_sponsoring keeps one invitation per operation_id and refuses a
different address under a used key with 409 operation_id_reused
(declared in the route's 409 response). Same shared world/transport helpers as
test_guest_passes_census_D02.py.
"""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.makerspaces.guest_pass_sponsoring import settle_invite
from apps.makerspaces.models import GuestPass, GuestPassInvite
from tests.census.adapters.d02_replay import prepare_replay, world_for
from tests.census.defects_census_D02 import replay_assertion
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network, seed_context  # noqa: F401
from tests.makerspaces.test_guest_passes import _space, _sponsor
from tests.makerspaces.test_membership_j1 import user

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership, pytest.mark.area_audit]
CASES = {"apps.makerspaces.views_guest_passes.SponsoredGuestsView:POST": ("browser", "native")}


@pytest.fixture(scope="module")
def sponsor_world(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock(), seed_context():
        space = _space("census-d02-sponsor")
        sponsor = _sponsor(space, "census-d02-sponsor-member")
        yield space, sponsor, user("census-d02-sponsored-guest"), user("census-d02-other-guest")


def _request(world, transport):
    space, sponsor, guest, _other = world
    url = reverse("member-sponsored-guests", args=[space.pk])
    return prepare_replay(world_for(space, sponsor, guest=guest), url, transport=transport,
                          values={"email": guest.email})


def _first(world, request):
    first = request.send()
    assert (first.status_code, first.data.get("code")) == (202, None), first.data
    # The id is kept with the invitation, never on the pass (decisions 2278, 2290). The worker makes the pass.
    invite = GuestPassInvite.objects.get(makerspace=world[0], invited_by=world[1])
    settle_invite(invite.pk)
    rows = GuestPass.objects.filter(makerspace=world[0], sponsor=world[1])
    assert list(rows.values_list("holder_id", "operation_id")) == [(world[2].pk, None)]
    assert AuditLog.objects.filter(action="membership.guest_invited",
                                   meta__operation_id=request.body["operation_id"]).count() == 1
    assert AuditLog.objects.filter(action="membership.guest_pass_issued", target_id=str(rows.get().pk)).count() == 1
    return first


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_sponsored_guest_retry_keeps_one_pass_and_the_generic_answer(sponsor_world, transport):
    request = _request(sponsor_world, transport)
    first = _first(sponsor_world, request)
    before = request.effects()
    replay = request.send()
    assert (replay.status_code, replay.data) == (202, first.data)
    unchanged(before)


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_sponsored_guest_key_cannot_bring_another_guest(sponsor_world, transport):
    request = _request(sponsor_world, transport)
    changed = request.changed({"email": sponsor_world[3].email})
    _first(sponsor_world, request)
    before = request.effects()
    refused = changed.send()
    with replay_assertion():
        assert (refused.status_code, refused.data.get("code")) == (409, "operation_id_reused")
        unchanged(before)

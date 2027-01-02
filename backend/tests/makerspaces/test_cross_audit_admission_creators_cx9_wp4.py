"""Different community admission creators contend for the same remaining slot."""
from itertools import permutations

import pytest
from django.db import connection
from rest_framework.exceptions import APIException

from apps.makerspaces import membership_services
from apps.makerspaces.membership_activation import _activate_membership
from apps.makerspaces.limits_usage import _COUNTERS
from apps.makerspaces.models import MakerspaceMembership
from tests.accounts.account_factories import make_membership
from tests.limits_0120.creator_races_cx7 import race_creators
from tests.makerspaces.test_admission_limits_cx7_p4b import member_world, snapshot
from tests.makerspaces.test_membership_j1 import member_role

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership]
KINDS = ["open", "claim", "reactivate"]


def mixed(first, second):
    space, actor, people, _, baseline = member_world("open")
    commands = []
    for kind, person in zip((first, second), people):
        if kind == "claim":
            row = membership_services.invite_membership(actor, space, person.email, member_role(space))
            commands.append(lambda person=person, pk=row.pk: membership_services.claim_invitation(person, pk))
        elif kind == "reactivate":
            make_membership(person, space, status="revoked")
            commands.append(lambda person=person: _activate_membership(actor, space, person, member_role(space), source="direct"))
        else:
            commands.append(lambda person=person: membership_services.request_membership(person, space))
    return space, people, baseline, commands


@pytest.mark.parametrize("first,second", list(permutations(KINDS, 2)))
def test_one_creator_uses_last_slot_other_creator_refuses_without_partial_rows(first, second, settings):
    settings.MANAGED_PLANS_ENABLED = False
    space, people, baseline, commands = mixed(first, second)
    commands[0]()
    before = snapshot()
    with pytest.raises(APIException) as refusal:
        commands[1]()
    assert refusal.value.status_code == 400
    assert refusal.value.detail["code"] == "limit_reached"
    assert snapshot() == before
    assert _COUNTERS["members"](space) == baseline + 1
    assert MakerspaceMembership.objects.filter(makerspace=space, user=people[0], status="active").count() == 1
    assert MakerspaceMembership.objects.filter(makerspace=space, user=people[1], status="active").count() == 0


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("first,second", list(permutations(KINDS, 2)))
def test_different_admission_creators_race_for_one_shared_slot(first, second, settings):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    settings.MANAGED_PLANS_ENABLED = False
    space, people, baseline, commands = mixed(first, second)
    assert race_creators(lambda index: commands[index]()) == [(201, "created"), (400, "limit_reached")]
    assert _COUNTERS["members"](space) == baseline + 1
    assert MakerspaceMembership.objects.filter(makerspace=space, user__in=people, status="active").count() == 1


@pytest.mark.parametrize("kind", KINDS)
def test_zero_member_capacity_preserves_pending_admission_until_allowance_restored(kind, settings):
    settings.MANAGED_PLANS_ENABLED = False
    space, people, baseline, commands = mixed(kind, "open")
    assert baseline == 0
    space.resource_limit_overrides = {"members": 0}
    space.save(update_fields=["resource_limit_overrides"])
    before = snapshot()
    with pytest.raises(APIException) as refusal:
        commands[0]()
    assert (refusal.value.status_code, refusal.value.detail["code"]) == (400, "limit_reached")
    assert snapshot() == before
    assert _COUNTERS["members"](space) == 0
    space.resource_limit_overrides = {"members": 1}
    space.save(update_fields=["resource_limit_overrides"])
    commands[0]()
    assert MakerspaceMembership.objects.filter(makerspace=space, user=people[0], status="active").count() == 1
    assert _COUNTERS["members"](space) == 1

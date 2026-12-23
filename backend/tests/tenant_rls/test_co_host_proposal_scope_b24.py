"""backend-B24 r2 F3: staff propose a member of an accepted co-host while row-level security is enforced."""
import pytest
from django.db import transaction

from apps.events.models import EventCollaborator
from tests.events.collab_helpers import client_for
from tests.events.organization_audience_helpers import audience_fixture, direct, local
from tests.events.test_person_admission_aud_security import propose, register, world
from tests.events.ticketing_helpers import event_space

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("in_transaction", [False, True])
def test_only_members_of_an_accepted_co_host_can_be_proposed(probe, in_transaction):
    _space, staff, event = world()
    partner, invited = event_space("b24-partner"), event_space("b24-invited")
    EventCollaborator.objects.create(event=event, makerspace=partner, status="accepted")
    EventCollaborator.objects.create(event=event, makerspace=invited)
    people = [local(space, f"b24-{space.slug}") for space in (partner, invited, event_space("b24-none"))]
    client = client_for(staff)

    def answers():
        return [propose(client, event, person.pk) for person in people]

    if in_transaction:
        with transaction.atomic():
            replies = answers()
    else:
        replies = answers()
    assert [reply.status_code for reply in replies] == [201, 404, 404], replies[0].data
    assert replies[1].content == propose(client, event, 99999999).content


def test_naming_an_organization_member_under_a_bound_transaction(probe):
    """r2 F11: the audience check answers for the one person named, out of many eligible ones."""
    from apps.events.person_admission import registrable_account
    from apps.organizations import audience
    from apps.tenant_rls.context import tenant_context
    venue, organizations, _sources, event, manager = audience_fixture()
    people = [direct(organizations[0], f"b24-eligible-{number}") for number in range(5)]
    with tenant_context(venue.pk), transaction.atomic():
        assert registrable_account(event, people[0].pk).pk == people[0].pk
        only = audience.User.objects.filter(pk=people[0].pk)
        assert list(audience.eligible_accounts([organizations[0].pk], only)) == [people[0]]
    assert register(client_for(manager), event, people[1].pk, email="desk@example.test",
                    phone="+15550199000").status_code == 201

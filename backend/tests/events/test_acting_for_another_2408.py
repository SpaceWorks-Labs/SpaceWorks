"""Decision 2408: check-in staff and a team leader read a guest's personal rule only when they manage members."""
from unittest import mock
from uuid import uuid4

import pytest

from apps.events import checkin_lists
from apps.events.hackathons.team_invitations import accept, join_request
from apps.events.hackathons.team_models import HackathonTeam
from apps.events.hackathons.team_workflow import create
from apps.events.models import EventRegistration
from apps.events.services_checkin import mark_attended
from apps.hardware_requests.lending_privacy import LendingRulesNotMet
from apps.makerspaces.community_policy import CommunityError
from tests.events.checkin_helpers import make_event, make_member, make_space, register
from tests.events.collab_helpers import make_staff
from tests.events.programme.admission.test_support import cmd, submitted, world  # noqa: F401

pytestmark = pytest.mark.django_db
MINORS = "apps.makerspaces.minors_guard.require_minor_clearance"
READS = "apps.hardware_requests.lending_privacy.may_see_rules"


def _refuse(*_a, **_k):
    raise CommunityError("guardian_consent_expired", "Consent expired.", 403)


@pytest.mark.parametrize("manages_members, refusal", [(False, LendingRulesNotMet), (True, CommunityError)])
def test_check_in_stays_shut_and_names_the_rule_only_to_a_member_manager(manages_members, refusal):
    space = make_space("acting-checkin")
    registration = register(make_event(space), make_member(space))
    with mock.patch(MINORS, side_effect=_refuse), mock.patch(READS, return_value=manages_members):
        with pytest.raises(refusal):
            mark_attended(registration, actor=make_staff(space))
    registration.refresh_from_db()
    assert registration.status == EventRegistration.Status.REGISTERED


@pytest.mark.parametrize("manages_members, refusal", [(False, LendingRulesNotMet), (True, CommunityError)])
def test_a_check_in_list_names_the_rule_only_to_a_member_manager(manages_members, refusal):
    space = make_space("acting-list")
    event = make_event(space)
    registration = register(event, make_member(space))
    staff = make_staff(space)
    row = checkin_lists.EventCheckInList.objects.create(makerspace=space, event=event, name="Lunch")
    with mock.patch.object(checkin_lists, "require_feature"), mock.patch("apps.events.feature_gates.require_feature"), \
            mock.patch(MINORS, side_effect=_refuse), \
            mock.patch(READS, return_value=manages_members), pytest.raises(refusal):
        checkin_lists.scan(event, actor=staff, list_id=row.pk, registration_id=registration.pk, operation_id=uuid4())
    assert not checkin_lists.EventCheckInListScan.objects.exists()


@pytest.mark.parametrize("manages_members, refusal", [(False, LendingRulesNotMet), (True, CommunityError)])
def test_a_team_leader_reads_no_personal_rule_of_who_asks_to_join(world, manages_members, refusal):  # noqa: F811
    type(world.config).objects.filter(pk=world.config.pk).update(finder_enabled=True)
    for member in (world.owner, world.other):
        submitted(world, member, state="confirmed")
    team = create(event_id=world.event.pk, actor=world.owner, data=cmd(0, name="Builders"))
    HackathonTeam.objects.filter(pk=team.pk).update(seeking_members=True)
    team = join_request(event_id=world.event.pk, team_id=team.pk, actor=world.other, data=cmd(team.version))
    asked = team.memberships.get(member=world.other)
    with mock.patch("apps.events.registration_access.require_registration_access", side_effect=_refuse), \
            mock.patch(READS, return_value=manages_members), pytest.raises(refusal):
        accept(event_id=world.event.pk, team_id=team.pk, actor=world.owner,
               data=cmd(team.version, request_id=asked.pk))
    asked.refresh_from_db()
    assert asked.state == "requested"

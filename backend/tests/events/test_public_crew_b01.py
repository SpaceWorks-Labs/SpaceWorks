"""backend-B01 F1/F6: the anonymous crew section names only people the open web may see, in bounded queries."""
import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.events.contributions import crew_reads, crew_workflow
from apps.events.models import EventCrewMember, EventParticipationSettings
from apps.makerspaces.minors import publish_terms, record_minor, revoke_consent, sign_consent
from apps.makerspaces.models_account_profile import AccountProfile
from apps.makerspaces.models_profiles import PublicHandle
from tests.events.collab_helpers import make_member
from tests.l21a_local.test_crew_and_lists import world

pytestmark = pytest.mark.django_db


def _public_crew_member(space, event, staff, name):
    member = make_member(space, name)
    AccountProfile.objects.update_or_create(
        user=member, defaults={"public_visible": True, "public_consented_at": timezone.now()})
    PublicHandle.objects.create(user=member, handle=name, changed_at=timezone.now())
    crew = crew_workflow.add(event, actor=staff, member=member, crew_role="Host")
    EventCrewMember.objects.filter(pk=crew.pk).update(show_publicly=True)
    return member


def _section(slug):
    space, event, staff = world(slug, "events.crew")
    EventParticipationSettings.objects.create(makerspace=space, event=event, crew_public_section=True)
    return space, event, staff


def test_a_minor_is_named_only_while_a_guardian_consent_is_current():
    space, event, staff = _section("crew-minor")
    member = _public_crew_member(space, event, staff, "crew-kid")
    assert [row["handle"] for row in crew_reads.public_crew(event)] == ["crew-kid"]
    profile = record_minor(staff, space, member, declared_under_age=True, guardian_name="Grown Up")
    assert crew_reads.public_crew(event) == []
    publish_terms(staff, space, "Consent text", "v1")
    consent = sign_consent(staff, profile, "Grown Up", accepted=True, method="staff_recorded")
    assert [row["handle"] for row in crew_reads.public_crew(event)] == ["crew-kid"]
    revoke_consent(staff, consent)
    assert crew_reads.public_crew(event) == []


def test_the_anonymous_section_costs_the_same_for_three_and_thirty_people():
    space, event, staff = _section("crew-many")

    def queries(expected):
        with CaptureQueriesContext(connection) as captured:
            assert len(crew_reads.public_crew(event)) == expected
        return len(captured)

    for index in range(3):
        _public_crew_member(space, event, staff, f"crew-n{index}")
    three = queries(3)
    for index in range(3, 30):
        _public_crew_member(space, event, staff, f"crew-n{index}")
    assert queries(30) == three

"""B04-r2 F3 / F5 (decision 2196): the remaining person-naming surfaces stay inside a limited organiser's unit."""
from types import SimpleNamespace

import pytest
from django.urls import reverse
from rest_framework.exceptions import NotFound

from apps.events.certificates import batches
from apps.events.hackathons.admission_models import HackathonConfig
from apps.events.hackathons.admission_stage_models import AdmissionStage, AdmissionStageReviewer
from apps.events.hackathons.views_stages import project
from apps.events.judging import exports, peoples_choice_ballots
from apps.events.judging.models_peoples_choice import PeoplesChoiceVote
from apps.accounts.models import User
from apps.events.models import EventRegistration
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.models_member_units import MemberUnit, MembershipUnit, StaffUnitScope
from tests.accounts.account_factories import grant_staff_role
from tests.events.checkin_helpers import client_for
from tests.events.programme.mentoring.helpers import led_team
from tests.events.collab_helpers import make_member
from tests.events.orders_helpers import l6_space, verified
from tests.events.test_registration_queue_a22 import _event


class World:
    """A space whose second space manager is limited to the unit holding `near`, not `far`."""

    def __init__(self, slug):
        self.space = l6_space(slug)
        self.space.enabled_modules = sorted(set(self.space.enabled_modules) | {"member_accounts", "membership"})
        self.space.enabled_features = sorted(set(self.space.enabled_features) | {
            "membership.units", "membership.unit_scoped_staff", "events.saved_views", "events.hackathons",
            "events.project_gallery", "events.peoples_choice"})
        self.space.save(update_fields=["enabled_modules", "enabled_features"])
        self.boss, self.lead = verified(f"{slug}-boss"), verified(f"{slug}-lead")
        grant_staff_role(self.boss, self.space, role_slug="space_manager")
        staff = grant_staff_role(self.lead, self.space, role_slug="space_manager")
        unit = MemberUnit.objects.create(makerspace=self.space, name="North", slug="north", code="N", path="/N/")
        StaffUnitScope.objects.create(makerspace=self.space, membership=staff, unit=unit)
        self.near, self.far = make_member(self.space, f"{slug}-near"), make_member(self.space, f"{slug}-far")
        MembershipUnit.objects.create(makerspace=self.space, unit=unit,
                                      membership=MakerspaceMembership.objects.get(makerspace=self.space, user=self.near))
        self.event = _event(self.space, "Scoped", capacity=10)
        for name, user in (("near", self.near), ("far", self.far)):
            EventRegistration.objects.create(event=self.event, member=user, name=name, email=user.email,
                                             status="registered", registration_audience="accounts")


def test_a_certificate_batch_naming_another_unit_is_refused_as_missing(monkeypatch):
    monkeypatch.setattr(batches.unit_scope, "allowed_ids", lambda *args: {1})
    prepared = SimpleNamespace(recipient=lambda kind, pk: SimpleNamespace(member_id=pk))
    batches._require_unit(object(), SimpleNamespace(makerspace_id=1), prepared,
                          [{"subject_kind": "registration", "subject_id": 1}])
    with pytest.raises(NotFound):
        batches._require_unit(object(), SimpleNamespace(makerspace_id=1), prepared,
                              [{"subject_kind": "registration", "subject_id": 2}])


@pytest.mark.django_db
def test_score_export_numbers_judges_outside_the_unit():
    world = World("unit-b04r2-export")
    User.objects.filter(pk__in=(world.near.pk, world.far.pk)).update(display_name="Named Judge")
    names = exports._judge_names({world.near.pk, world.far.pk}, names_visible=True, unit_ids={world.near.pk})
    assert names[world.near.pk] == "Named Judge" and names[world.far.pk].startswith("Judge ")


@pytest.mark.django_db
def test_speaker_picker_offers_only_the_unit():
    world = World("unit-b04r2-speaker")
    url = reverse("admin-event-speaker-candidates", kwargs={"pk": world.event.pk})
    found = client_for(world.lead).get(url, {"search": "unit-b04r2-speaker-"})
    assert found.status_code == 200, found.data
    ids = {row["id"] for row in found.data["results"]}
    assert world.near.pk in ids and world.far.pk not in ids


@pytest.mark.django_db
def test_registration_export_leaves_out_other_units():
    world = World("unit-b04r2-list")
    url = reverse("events-programme-admin-staff-list-export", kwargs={"pk": world.event.pk, "list_key": "registrations"})
    answer = client_for(world.lead).get(url)
    assert answer.status_code == 200
    text = b"".join(answer.streaming_content).decode()
    assert "unit-b04r2-list-near" in text and "unit-b04r2-list-far" not in text


@pytest.mark.django_db
def test_stage_panel_keeps_every_reviewer_but_names_only_the_unit():
    world = World("unit-b04r2-panel")
    stage = AdmissionStage.objects.create(event=world.event, position=1, name="Review", state="open")
    AdmissionStageReviewer.objects.create(stage=stage, reviewer=world.boss, added_by=world.boss)
    panel = project(stage, world.lead)["panel"]
    assert [row["reviewer_id"] for row in panel] == [world.boss.pk]
    assert panel[0]["label"] == "Reviewer 1"


@pytest.mark.django_db
def test_ballots_of_another_unit_are_not_listed():
    world = World("unit-b04r2-vote")
    HackathonConfig.objects.create(event=world.event, enabled=True)
    team = led_team(world.event, world.boss, "Voted for")
    for voter in (world.near, world.far):
        PeoplesChoiceVote.objects.create(event=world.event, voter=voter, team=team)
    _event, rows, _published = peoples_choice_ballots.listing(world.event.pk, actor=world.lead)
    assert [row.voter_id for row in rows] == [world.near.pk]

"""unit-scope-3 F2, F7, F10 (decision 2242): the card studio, photo batches, ID programmes and staff cards.

The cases marked `django_db` need PostgreSQL; the others do not.
"""
from types import SimpleNamespace as NS

import pytest
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.accounts.models import User
from apps.makerspaces import member_unit_scope as scope
from tests.admin_api.unit_scope_3_support import (  # noqa: F401
    A, ACTOR, SPACE, forbids, limits, refused, three,
)


def test_staff_cards_and_programmes_are_whole_space(limits, monkeypatch):
    from apps.admin_api import permissions
    from apps.card_designs import holder_samples, jobs, staff_card_access
    from apps.id_programmes import access
    found = lambda row: lambda **kwargs: NS(first=lambda: row)  # noqa: E731
    monkeypatch.setattr(staff_card_access.Makerspace.objects, "filter", found(SPACE))
    monkeypatch.setattr(User.objects, "filter", found(ACTOR))
    monkeypatch.setattr(staff_card_access, "require_membership_feature", lambda *args: None)
    monkeypatch.setattr(access, "programmes_on", lambda space: True)
    row = NS(makerspace=SPACE, makerspace_id=7)
    monkeypatch.setattr(permissions, "gate_local_action", lambda *args, **kwargs: row)
    job = NS(requested_by_id=3, makerspace_id=7, makerspace=SPACE, scope="staff_cards", targets=[1])
    design = NS(domain="staff_cards", makerspace_id=7, makerspace=SPACE)
    assert staff_card_access.space_for(ACTOR, 7) is SPACE
    assert access.programme_for(ACTOR, 1) is row and access.can_manage(ACTOR, row)
    assert jobs.requester_can_manage(job)
    assert access.whole_space_rows(ACTOR, [row]) == [row]

    limits.narrow = {A.MANAGE_MEMBER_CARDS, A.MANAGE_STAFF, A.VIEW_ID_PROGRAMMES, A.MANAGE_ID_PROGRAMMES}
    assert refused(staff_card_access.space_for, ACTOR, 7)
    assert refused(access.programme_for, ACTOR, 1) and refused(access.card_for, ACTOR, 1, access.MANAGE)
    assert not access.can_manage(ACTOR, row)
    assert not jobs.requester_can_manage(job)
    assert refused(access.whole_space_rows, ACTOR, [row]) and access.whole_space_rows(ACTOR, []) == []
    assert refused(holder_samples._queryset, design, ACTOR)
    assert refused(holder_samples._queryset, NS(domain="id_programme", makerspace_id=7, makerspace=SPACE), ACTOR)


def test_programmes_of_another_space_are_still_listed(limits, monkeypatch):
    from apps.id_programmes import access
    monkeypatch.setattr(scope, "_is_narrowed", lambda actor, space_id, action=None: space_id == 7)
    here, there = NS(makerspace_id=7), NS(makerspace_id=8)
    assert access.whole_space_rows(ACTOR, [here, there]) == [there]


def test_a_colleagues_event_photo_batch_does_not_exist_for_a_limited_organiser(limits, monkeypatch):
    from apps.card_designs import photo_batch_holders as roster
    monkeypatch.setattr(roster, "authorise", lambda *args: (SPACE, "event"))
    batch = NS(kind="event_card", makerspace_id=7, event_id=1, created_by_id=99)
    assert roster.authorise_batch(ACTOR, batch) == (SPACE, "event")
    limits.narrow = {A.MANAGE_EVENTS}
    with pytest.raises(NotFound):
        roster.authorise_batch(ACTOR, batch)
    batch.created_by_id = ACTOR.pk
    assert roster.authorise_batch(ACTOR, batch) == (SPACE, "event")


def _event_with_two_cards(world):
    from apps.events.models import Event, EventIdCard, EventRegistration
    now = timezone.now()
    event = Event.objects.create(makerspace=world.space, title="Night", status="published",
                                 starts_at=now, ends_at=now + timezone.timedelta(hours=2))
    rows = {}
    for key, membership in (("near", world.near), ("far", world.far)):
        user = membership.user
        registration = EventRegistration.objects.create(event=event, member=user, name=user.username,
                                                        email=f"{key}@example.test", status="registered")
        rows[key] = EventIdCard.objects.create(
            makerspace=world.space, event=event, registration=registration, person=user, printed_name=key,
            status="active", valid_until=now + timezone.timedelta(days=1))
    return event, rows


@pytest.mark.django_db(transaction=True)
def test_the_studio_the_batch_and_the_job_see_only_the_units_people():
    from apps.card_designs import holder_samples, jobs, photo_batch_holders as roster
    from apps.card_designs.models import CardDesign
    world, _lead, _boss, unlimit = three("us3-cards", "events.id_cards", modules=("events",))
    event, rows = _event_with_two_cards(world)
    job = NS(requested_by_id=world.lead.pk, scope="event", scope_id=event.pk, makerspace_id=world.space.pk,
             targets=[rows["near"].pk, rows["far"].pk])

    def seen(actor):
        card = CardDesign(makerspace=world.space, domain="event_card", event=event)
        ticket = CardDesign(makerspace=world.space, domain="event_ticket", event=event)
        batch = NS(kind="event_card", created_by=actor)
        return ({row.pk for row in holder_samples._queryset(card, actor)[1]},
                {row.member_id for row in holder_samples._queryset(ticket, actor)[1]},
                {row["id"] for row in roster.holders(batch, world.space, event, actor)})

    everyone = ({rows["near"].pk, rows["far"].pk}, {world.near.user_id, world.far.user_id},
                {rows["near"].pk, rows["far"].pk})
    assert seen(world.lead) == ({rows["near"].pk}, {world.near.user_id}, {rows["near"].pk})
    assert seen(world.boss) == everyone
    assert roster.load_card("event_card", world.space, rows["far"].pk, event, actor=world.lead) is None
    assert not jobs.requester_can_manage(job)
    job.targets = [rows["near"].pk]
    assert jobs.requester_can_manage(job)
    unlimit()
    assert seen(world.lead) == everyone


@pytest.mark.django_db(transaction=True)
def test_staff_cards_refuse_a_limited_lead_only():
    world, lead, boss, unlimit = three("us3-staff", "membership.staff_cards")
    for name in ("admin-staff-cards", "admin-staff-card-settings"):
        assert forbids(lead.get(world.url(name))) and boss.get(world.url(name)).status_code == 200
    unlimit()
    assert lead.get(world.url("admin-staff-cards")).status_code == 200


@pytest.mark.django_db(transaction=True)
def test_id_programmes_refuse_a_limited_lead_only():
    from django.urls import reverse
    from apps.id_programmes import services
    from apps.organizations.models import Organization, OrganizationMakerspace
    world, lead, boss, unlimit = three("us3-prog", "membership.id_programmes")
    organization = Organization.objects.create(name="Org us3", slug="org-us3")
    OrganizationMakerspace.objects.create(organization=organization, makerspace=world.space, relationship="owner")
    listing = reverse("admin-organization-id-programmes", kwargs={"organization_id": organization.pk})
    assert lead.get(listing).status_code == 200  # nothing is hidden yet, so nothing is refused
    programme = services.create(world.boss, organization, world.space, {"name": "Student ID"})
    one = reverse("admin-id-programme-cards", kwargs={"pk": programme.pk})
    assert forbids(lead.get(listing)) and forbids(lead.get(one))
    assert forbids(lead.post(listing, {"makerspace_id": world.space.pk, "name": "Mine"}, format="json"))
    assert len(boss.get(listing).json()) == 1 and boss.get(one).status_code == 200
    unlimit()
    assert lead.get(one).status_code == 200


def test_a_batch_shows_only_files_matched_to_the_people_in_reach(limits):
    """r2 F4, decision 2312."""
    from apps.card_designs import photo_batch_holders as roster
    near, far = NS(holder_id=1, candidates=[1]), NS(holder_id=2, candidates=[2])
    both, strangers = NS(holder_id=None, candidates=[1, 2]), NS(holder_id=None, candidates=[2, 3])
    unmatched = NS(holder_id=None, candidates=[])
    rows = [near, far, both, strangers, unmatched]
    batch = NS(kind="event_card", makerspace_id=7)
    assert roster.visible_items(rows, batch, ACTOR, {1}) == rows
    limits.narrow = {A.MANAGE_EVENTS}
    assert roster.visible_items(rows, batch, ACTOR, {1}) == [near, both, unmatched]


@pytest.mark.django_db(transaction=True)
def test_a_batch_from_before_the_limit_hides_the_other_units_photos():
    from apps.card_designs.models_cutout import CardPhotoBatch, CardPhotoBatchItem
    world, lead, _boss, unlimit = three("us3-batch", "events.id_cards", modules=("events",))
    event, cards = _event_with_two_cards(world)
    batch = CardPhotoBatch.objects.create(makerspace=world.space, kind="event_card", event_id=event.pk,
                                          created_by=world.lead, holders_consented=True, file_count=2,
                                          expires_at=timezone.now() + timezone.timedelta(days=1))
    items = {key: CardPhotoBatchItem.objects.create(batch=batch, position=place, filename=f"{key}.png",
                                                    file_key=f"card-photo-batches/{key}.png", match_kind="name",
                                                    holder_id=card.pk, candidates=[card.pk])
             for place, (key, card) in enumerate(cards.items(), start=1)}
    url = world.url("admin-card-photo-batch", batch_id=batch.pk)

    def names():
        return {row["filename"] for row in lead.get(url).json()["items"]}

    def choose(key):
        return lead.patch(world.url("admin-card-photo-batch-item", batch_id=batch.pk, item_id=items[key].pk),
                          {"decision": "skip"}, format="json").status_code
    assert names() == {"near.png"} and "far.png" not in lead.get(url).content.decode()
    assert choose("far") == 404 and choose("near") == 200
    unlimit()
    assert names() == {"near.png", "far.png"} and choose("far") == 200

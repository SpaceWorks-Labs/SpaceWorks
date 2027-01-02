from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.utils import timezone

from apps.card_designs import job_outputs, job_runner, jobs
from apps.card_designs.default_templates import build as build_template, default_document
from apps.card_designs.models import CardDesign, CardJob, CardVerifyToken
from apps.card_designs.resolution_roles import resolve_event_card
from apps.id_programmes import cards
from apps.makerspaces import member_unit_assign
from apps.makerspaces.models import Makerspace, MakerspaceMembership, MembershipTitle, MembershipTitleAssignment
from apps.makerspaces.models_member_units import StaffUnitScope
from tests.card_designs.flow_cd_world import pair, rich_world, send
from tests.l3_local.helpers import card_event, card_space, issue, manager, member
from tests.parity_0120.o_b1.helpers import tree, units_space

pytestmark = pytest.mark.django_db


def test_explicit_ids_and_saved_member_jobs_follow_current_unit_scope(monkeypatch):
    space, boss = units_space("bulk-units")
    actor = manager(space, "scoped")
    south, kochi, north = tree(boss, space)
    inside, outside = [member(space, f"holder-{index}")[1] for index in (1, 2)]
    member_unit_assign.assign_member_unit(boss, inside, kochi.pk)
    member_unit_assign.assign_member_unit(boss, outside, north.pk)
    inside_card, outside_card = [issue(space, holder, by=boss) for holder in (inside, outside)]
    old, _ = jobs.enqueue(actor, space, "zip", scope="member_cards", targets=[inside_card.pk, outside_card.pk])
    old.state, old.result_key = "succeeded", "private/job.pdf"
    old.result_expires_at = timezone.now() + timedelta(days=1)
    old.save()
    StaffUnitScope.objects.create(makerspace=space, unit=south,
                                  membership=MakerspaceMembership.staff_tracks.get(makerspace=space, user=actor))
    args = {"makerspace_id": space.pk}
    queue = send(actor, "admin-member-card-jobs", args, {"kind": "email", "card_ids": [inside_card.pk, outside_card.pk]})
    assert pair(queue) == (201, None)
    assert CardJob.objects.get(pk=queue.json()["id"]).targets == [inside_card.pk]
    output = send(actor, "admin-card-job-result", {"pk": old.pk}, method="get")
    assert pair(output) == (404, "not_found")
    old.state = "queued"
    old.save(update_fields=["state"])
    work = Mock()
    monkeypatch.setattr(job_runner, "_do_chunk", work)
    assert job_runner.run_chunk(old.pk) is False
    old.refresh_from_db()
    assert (old.state, old.error_code) == ("cancelled", "requester_revoked")
    work.assert_not_called()


def test_photo_cleanup_job_cannot_be_applied_to_same_id_in_another_holder_kind(monkeypatch):
    w = rich_world("cleanup-kind")
    cards.decide(w.sm, w.prog, "approve", [w.pc.pk])
    type(w.pc).objects.filter(pk=w.pc.pk).update(user=w.mem)
    cleanup = CardJob.objects.create(makerspace=w.space, kind="photo_cleanup", scope="member_cards",
                                        requested_by=w.mem, idempotency_key="wrong-holder-kind",
                                        targets=[w.pc.pk], state="succeeded", result_key="private/cleanup")
    apply = Mock()
    monkeypatch.setattr("apps.card_designs.photo_cleanup.accept", apply)
    result = send(w.mem, "member-card-photo-accept", {"kind": "programme_card", "card_id": w.pc.pk},
                  {"job_id": cleanup.pk})
    assert pair(result) == (404, "not_found")
    apply.assert_not_called()


def test_public_check_hides_a_token_whose_holder_has_another_tenant(monkeypatch):
    w = rich_world("verification-token-tenant")
    other = rich_world("verification-foreign-holder")
    tree = Mock()
    tree.filter.return_value.first.return_value = SimpleNamespace(
        makerspace=w.space, makerspace_id=w.space.pk, holder_kind="member_card", holder_id=other.mc.pk)
    monkeypatch.setattr(CardVerifyToken.objects, "select_related", Mock(return_value=tree))
    result = send(None, "public-card-verification", {"token": "A" * 43}, method="get")
    assert pair(result) == (404, "not_found")


def test_archived_space_event_cards_use_the_shipped_fallback():
    kind = "event_card"
    space = card_space("event-card-servability", features=("events.id_cards", "events.badge_designer",
                                                          "events.role_badges"))
    event = card_event(space)
    attendee, crew = [
        CardDesign.objects.create(
            makerspace=space, domain=kind, event=event, card_role=role,
            document=document, published_document=document, published_revision=1, status=CardDesign.Status.PUBLISHED,
        )
        for role, document in ((None, build_template("bold", kind)), ("crew", build_template("minimal", kind)))
    ]
    expected = {"attendee": attendee, "crew": crew, "speaker": attendee}
    for role, design in expected.items():
        assert resolve_event_card(space.pk, event.pk, None, (), role) == (design.published_document, design)

    Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())

    for role in expected:
        assert resolve_event_card(space.pk, event.pk, None, (), role) == (default_document(kind), None)


@pytest.mark.parametrize("state", ["archived", "suspended"])
def test_unservable_member_card_job_chunk_renders_no_members(monkeypatch, state):
    kind = "member_card"
    space = card_space("member-card-servability")
    membership = member(space)[1]
    card = issue(space, membership)
    title = MembershipTitle.objects.create(makerspace=space, name="Elder")
    MembershipTitleAssignment.objects.create(makerspace=space, membership=membership, title=title, is_primary=True)
    job = CardJob(makerspace=space, kind="bulk_sheet", scope="member_cards")
    render_sheets = Mock(return_value=b"member-sheet")
    monkeypatch.setattr(job_outputs, "render_sheets", render_sheets)

    loaded = job_runner._cards(job, kind, [card.pk])
    assert loaded == [card]
    assert job_outputs.render_chunk(job, kind, loaded) == (b"member-sheet", "application/pdf", [])
    [(document, context)] = render_sheets.call_args.args[0]
    assert context.values["title"] == title.name
    render_sheets.reset_mock()

    spaces = Makerspace.objects.filter(pk=space.pk)
    if state == "archived":
        spaces.update(archived_at=timezone.now())
    else:
        spaces.update(lifecycle_state=Makerspace.LifecycleState.SUSPENDED)

    loaded = job_runner._cards(job, kind, [card.pk])
    assert loaded == []
    assert job_outputs.render_chunk(job, kind, loaded) == (None, "", [])
    render_sheets.assert_not_called()

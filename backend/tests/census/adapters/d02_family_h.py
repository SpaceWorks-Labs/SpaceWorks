"""D02 round 11 family H: sponsor winner proposal.

``SponsorWinnerProposal.post`` needs a sponsor-representative actor: a sponsor with a track, an approved ``sponsor_rep`` role
whose entitlement carries ``view_sponsor_track`` for that track, a prize the sponsor proposes winners for
(``winner_selection_mode == sponsor_proposal``) and a current, eligible project snapshot that carries the track and the
prize. Sponsors, entitlements and snapshot track/prize references have no admin writer in the census world, so those rows
are created exactly as ``tests/events/test_sponsor_routes_cx11a_a2.py::sponsor_world`` creates them; the project, the
snapshot and the prize come from the real judging/submission writers.
"""
ADMIN = "/api/v1/admin/events/<int:pk>/"
PROPOSE = ADMIN + "sponsors/<int:sponsor_id>/prizes/<int:prize_id>/propose/"


def propose_world(world, operation, actor):
    if "d02h_sponsor" in world.objects:
        return
    from apps.events.models import (EventGrantEntitlement, EventRoleAssignment, EventSponsor, EventSponsorTrack,
                                    EventStaffGrant, HackathonTrack, SnapshotPrize, SnapshotTrack)
    from apps.events.judging.definitions_workflow import save_definition
    from tests.census.adapters.d02_judging_world import judging
    from tests.census.adapters.d02_workflow_worlds import envelope

    judging(world, finalized=False, published=False, round_state="draft")
    event, prize, snapshot = world.objects["event"], world.objects["prize"], world.objects["snapshot"]
    space = event.makerspace
    track = HackathonTrack.objects.get(pk=save_definition(
        event.pk, actor=actor, kind="tracks", data=envelope(name="D02 sponsor track"))["id"])
    sponsor = EventSponsor.objects.create(event=event, makerspace=space, label="D02 proposing sponsor")
    EventSponsorTrack.objects.create(event=event, makerspace=space, sponsor=sponsor, track=track)
    role = EventRoleAssignment.objects.create(event=event, makerspace=space, member=actor, role="sponsor_rep",
        sponsor=sponsor, state="approved", approved_by=actor, track_ids=[track.pk])
    grant = EventStaffGrant.objects.create(event=event, makerspace=space, user=actor, granted_by=actor,
        permissions=["view_sponsor_track"])
    EventGrantEntitlement.objects.create(event=event, makerspace=space, grant=grant, source_kind="role",
        role_assignment=role, permissions=["view_sponsor_track"], track_ids=[track.pk], created_by=actor)
    SnapshotTrack.objects.get_or_create(snapshot=snapshot, track=track)
    SnapshotPrize.objects.get_or_create(snapshot=snapshot, prize=prize)
    prize.sponsor, prize.winner_selection_mode = sponsor, "sponsor_proposal"
    prize.save(update_fields=["sponsor", "winner_selection_mode"])
    world.objects["d02h_sponsor"] = sponsor


def _propose_values(world, operation, serializer, bindings):
    prize = world.objects["prize"]
    prize.refresh_from_db()
    return {"expected_version": prize.version, "snapshot_id": world.objects["snapshot"].pk}


HOOKS = {PROPOSE: propose_world}
VALUES = {PROPOSE: _propose_values}


SUBMIT = "/api/v1/member/makerspaces/<int:makerspace_id>/events/<int:pk>/application/submit/"


def submit_world(world, operation, actor):
    """The applicant's DRAFT application (the admission world) is the whole state this submit needs.

    ``d07_workflow_rows.programme_rows`` would otherwise seed the actor as a confirmed participant of the same event
    (application + team + stage form), but one person holds one application per event (ha_event_member_unique) and the
    draft is already theirs: the participant seed would reuse the draft, and its stage-form catch-up then finds no
    eligible participant. Marking the programme as built makes ``programme_rows`` return the world as it is."""
    world.objects.setdefault("d07_programme", world.objects["event"])


HOOKS[SUBMIT] = submit_world


CANCEL = ADMIN + "broadcasts/<int:campaign_id>/cancel/"


def _cancel_values(world, operation, serializer, bindings):
    """The versioned composer cancellation names the draft's current version (the d02_family_c.composer draft)."""
    campaign = world.objects["campaign"]
    campaign.refresh_from_db()
    return {"expected_version": campaign.version}


VALUES[CANCEL] = _cancel_values


QUEUE = ADMIN + "broadcasts/<int:campaign_id>/queue/"


def legacy_draft_world(world, operation, actor):
    """A legacy (v1) draft: the only campaign the empty-body queue action accepts (a v2 draft is scheduled by its preview)."""
    if "d02h_legacy_draft" in world.objects:
        return
    from apps.events.models_broadcasts import EventBroadcast
    event = world.objects["event"]
    response = world.clients["browser"].post(f"/api/v1/admin/events/{event.pk}/broadcasts/", {
        "subject": "D02 legacy draft", "body": "Hello", "render_schema_version": 1, "statuses": ["registered"],
        "attendance": "any", "design": "classic", "ctas": []}, format="json")
    assert response.status_code == 201, (response.status_code, getattr(response, "data", None))
    campaign = EventBroadcast.objects.get(pk=response.data["id"])
    world.objects.update(campaign=campaign, d02h_legacy_draft=campaign, **{"events.EventBroadcast": campaign})


HOOKS[QUEUE] = legacy_draft_world

"""D02 round 11 family J: the member's People's choice ballot.

A ballot is cast for a LIVE public gallery project of ANOTHER team, in the open voting window. So the world is: a project
whose team a peer leads (``judging(as_judge=True)`` builds exactly that, and seeds the project the real writers froze), the
peer's explicit gallery consent, the staff publication of the gallery, and People's choice switched on with a window that
is open now. Each step is the product's own writer (``gallery_consent_workflow.grant``, ``gallery_workflow.publish``,
``peoples_choice.update``); nothing is inserted by hand.

HOOKS_FIRST: the default submissions seed would otherwise freeze the project before judging could attach the prize to it
(see d02_family_c2.gallery_corrected).
"""
from datetime import timedelta
from uuid import uuid4

from django.utils import timezone

MEMBER = "/api/v1/member/makerspaces/<int:makerspace_id>/events/<int:pk>/"
VOTE = MEMBER + "peoples-choice/vote/"


def vote_world(world, operation, actor):
    if "d02j_entry" in world.objects:
        return
    from apps.events.judging import peoples_choice
    from apps.events.submissions import gallery_consent_workflow as consent
    from apps.events.submissions import gallery_workflow
    from apps.events.submissions.gallery_models import GalleryEntry
    from tests.census.adapters.d02_judging_world import judging
    from tests.census.adapters.d02_workflow_worlds import envelope, for_operation

    if "judging_round" not in world.objects:
        judging(world, finalized=False, published=False, round_state="draft", as_judge=True)
    for_operation(operation, world)
    event, project = world.objects["event"], world.objects["submission"]
    project.refresh_from_db()
    consent.grant(event.pk, project.team_id, actor=project.team.leader, data={
        "operation_id": str(uuid4()), "expected_version": 0, "snapshot_id": project.current_snapshot_id,
        "metadata_public": True, "asset_ids": [], "link_ids": [], "consent": True})
    gallery_workflow.publish(event.pk, actor=actor, data={
        "operation_id": str(uuid4()), "expected_version": 0, "snapshot_ids": [project.current_snapshot_id]})
    now = timezone.now()
    peoples_choice.update(event.pk, actor=actor, data=envelope(
        0, enabled=True, opens_at=(now - timedelta(hours=1)).isoformat(), closes_at=(now + timedelta(hours=2)).isoformat()))
    world.objects["d02j_entry"] = GalleryEntry.objects.filter(event=event).order_by("-pk").first()


def _vote_values(world, operation, serializer, bindings):
    return {"entry_public_id": str(world.objects["d02j_entry"].public_id), "expected_version": 0}


HOOKS = {VOTE: vote_world}
HOOKS_FIRST = {VOTE}
VALUES = {VOTE: _vote_values}

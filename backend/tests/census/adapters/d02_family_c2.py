"""D02 family lane C (2/2): teams import, finalists and gallery, seeded through the real writers.

Same contract as ``d02_family_c``: ``HOOKS`` prepare state, ``VALUES`` supply the body facts only the
prepared state knows. Each builder first runs the family's default seed (``for_operation`` is idempotent
per world), then adds the one extra fact its route needs.
"""
from uuid import uuid4

from tests.census.adapters.d02_workflow_worlds import envelope, for_operation

ADMIN = "/api/v1/admin/events/<int:pk>/"


def _default(world, operation):
    for_operation(operation, world)


# ---- teams import (mentoring) ---------------------------------------------------------------------
def _rows(world):
    from apps.events.contributions.ports import ports
    team, event = world.objects["team"], world.objects["event"]
    members = list(ports().teams.member_ids(event_id=event.pk, team_id=team.pk))
    return [{"team_id": team.pk, "member_ids": sorted(members), "alias": "D02 import alias"}]


def import_preview(world, operation, actor):
    _default(world, operation)


def import_commit(world, operation, actor):
    """Commit needs the unexpired, unconsumed preview the product's own preview writes."""
    from apps.events.mentoring import import_workflow
    _default(world, operation)
    if "import_preview" in world.objects:
        return
    result = import_workflow.preview(actor=world.actor, event_id=world.objects["event"].pk,
        payload={"operation_id": uuid4(), "expected_version": 0, "rows": _rows(world)})
    world.objects["import_preview"] = result.row


def _commit_values(world):
    row = world.objects["import_preview"]
    row.refresh_from_db()
    return {"preview_token": str(row.token), "mapping_sha256": row.mapping_sha256, "expected_version": row.version}


# ---- finalists (judging) --------------------------------------------------------------------------
def _target_round(world):
    from apps.events.judging.definitions_workflow import save_definition
    from apps.events.judging.models_definitions import JudgingRound
    if "target_round" not in world.objects:
        data = save_definition(world.objects["event"].pk, actor=world.actor, kind="judging-rounds", data=envelope(
            key="d02-finalists-target", mode="weighted_1_5", criteria=[{"key": "quality", "label": "Quality",
            "weight": "1", "anchors": {str(n): str(n) for n in range(1, 6)}}]))
        world.objects["target_round"] = JudgingRound.objects.get(pk=data["id"])
    world.objects["target_round"].refresh_from_db()
    return world.objects["target_round"]


def _selection(world):
    return {"source_round_id": world.objects["judging_round"].pk, "target_round_id": world.objects["target_round"].pk,
            "selection": "manual", "snapshot_ids": [world.objects["snapshot"].pk]}


def _preview(world, values):
    """Ranking reads the frozen snapshots' private project rows: run it under the same live read admission the
    product's own post-commit readers use (notice_admission.run_admitted); the caller holds no request admission."""
    from apps.events.judging import finalists
    from apps.events.notice_admission import run_admitted
    event = world.objects["event"]
    return run_admitted(event, lambda: finalists.preview(event.pk, actor=world.actor, params=values))


def finalists_apply(world, operation, actor):
    _default(world, operation)
    _target_round(world)


def finalists_publish(world, operation, actor):
    """Publish needs the advance the product's own apply writes into the draft round."""
    from apps.events.judging import finalists
    from apps.events.judging.models_finalists import FinalistAdvance
    finalists_apply(world, operation, actor)
    event, target = world.objects["event"], _target_round(world)
    if "advance" not in world.objects:
        values = _selection(world)
        plan = _preview(world, values)
        finalists.apply(event.pk, actor=world.actor, data={
            **values, "operation_id": str(uuid4()), "expected_version": target.version, "fingerprint": plan["fingerprint"]})
        world.objects["advance"] = FinalistAdvance.objects.get(event=event, target_round=target)
    _target_round(world)


def _apply_values(world):
    values = _selection(world)
    plan = _preview(world, values)
    return {**values, "fingerprint": plan["fingerprint"], "expected_version": _target_round(world).version}


def _publish_values(world):
    return {"advance_id": world.objects["advance"].pk, "expected_version": _target_round(world).version}


# ---- gallery --------------------------------------------------------------------------------------
def _consent(world):
    """The team leader's explicit gallery consent for the frozen project (grant is a real command)."""
    from apps.events.submissions import gallery_consent_workflow as consent
    from apps.events.submissions.gallery_models import GalleryConsent
    project = world.objects["submission"]
    if not GalleryConsent.objects.filter(event=world.objects["event"], team_id=project.team_id).exists():
        consent.grant(world.objects["event"].pk, project.team_id, actor=world.actor, data={
            "operation_id": str(uuid4()), "expected_version": 0, "snapshot_id": _snapshot(world).pk,
            "metadata_public": True, "asset_ids": [], "link_ids": [], "consent": True})


def _snapshot(world):
    project = world.objects["submission"]
    project.refresh_from_db()
    return project.current_snapshot


def _published(world):
    from apps.events.submissions import gallery_workflow
    from apps.events.submissions.gallery_models import GalleryPublication
    event = world.objects["event"]
    if not GalleryPublication.objects.filter(event=event).exists():
        gallery_workflow.publish(event.pk, actor=world.actor, data={
            "operation_id": str(uuid4()), "expected_version": 0, "snapshot_ids": [_snapshot(world).pk]})
    world.objects["publication"] = GalleryPublication.objects.get(event=event)


def gallery_publish(world, operation, actor):
    _default(world, operation)
    _consent(world)


def gallery_published(world, operation, actor):
    gallery_publish(world, operation, actor)
    _published(world)


def gallery_corrected(world, operation, actor):
    """A correction names an existing result revision, so judging runs first (it seeds the project itself).

    HOOKS_FIRST: the default submissions seed would otherwise submit the project BEFORE judging could attach the prize
    to it, and finalize then refuses 'The project is not eligible for this prize' (a frozen snapshot keeps no prize_ids)."""
    from tests.census.adapters.d02_judging_world import judging
    if "judging_round" not in world.objects:
        judging(world, finalized=True, published=False)
    gallery_published(world, operation, actor)


def _gallery_values(world, operation):
    label = operation.path.rstrip("/").rsplit("/", 1)[-1]
    if label == "publish":
        return {"expected_version": 0, "snapshot_ids": [_snapshot(world).pk], "result_revision_id": None}
    world.objects["publication"].refresh_from_db()
    version = world.objects["publication"].version
    if label == "amend":
        return {"expected_version": version, "snapshot_id": _snapshot(world).pk, "reason": "D02 reviewed amendment"}
    return {"expected_version": version, "result_revision_id": world.objects["result"].pk,
            "reason": "D02 reviewed correction"}


HOOKS = {
    ADMIN + "teams-import/preview/": import_preview, ADMIN + "teams-import/commit/": import_commit,
    ADMIN + "finalists/apply/": finalists_apply, ADMIN + "finalists/publish/": finalists_publish,
    ADMIN + "gallery/publish/": gallery_publish, ADMIN + "gallery/amend/": gallery_published,
    ADMIN + "gallery/correct-result/": gallery_corrected,
}
HOOKS_FIRST = {ADMIN + "gallery/correct-result/"}
VALUES = {
    ADMIN + "teams-import/preview/": lambda world, operation, serializer, bindings: {
        "expected_version": 0, "rows": _rows(world)},
    ADMIN + "teams-import/commit/": lambda world, operation, serializer, bindings: _commit_values(world),
    ADMIN + "finalists/apply/": lambda world, operation, serializer, bindings: _apply_values(world),
    ADMIN + "finalists/publish/": lambda world, operation, serializer, bindings: _publish_values(world),
    **{ADMIN + f"gallery/{name}/": (lambda world, operation, serializer, bindings: _gallery_values(world, operation))
       for name in ("publish", "amend", "correct-result")},
}

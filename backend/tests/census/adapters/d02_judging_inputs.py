"""Judging bodies reference the actual rubric, frozen project and result revision."""


def values_for(operation, serializer, world, bindings):
    from apps.events.judging.serializers import (
        AssignInput, PrizeInput, PublishResultInput, ResultsInput, RoundInput, TrackInput,
    )
    facts, label = {}, operation.view_key.rsplit(".", 1)[-1]
    if isinstance(serializer, TrackInput):
        facts["name"] = "D02 replay definition"
    if isinstance(serializer, PrizeInput):
        facts.update(kind="cash", amount_per_winner="12.50")
    if isinstance(serializer, RoundInput):
        row = world.objects["judging_round"]
        facts.update(key=row.key if "round_id" in bindings else "d02-replay-round", mode="weighted_1_5",
            criteria=[{"key": "quality", "label": "Quality", "weight": "1",
                       "anchors": {str(n): str(n) for n in range(1, 6)}}])
    if isinstance(serializer, ResultsInput):
        round_, prize, snapshot = (world.objects[key] for key in ("judging_round", "prize", "snapshot"))
        facts.update(round_ids=[round_.pk], integrity_reviewed=True,
                     awards=[{"prize_id": prize.pk, "snapshot_id": snapshot.pk, "rank": 1, "public_requested": False}])
        if label == "ResultsCorrect":
            facts["reason"] = "D02 reviewed result correction"
    if isinstance(serializer, PublishResultInput):
        facts["result_revision_id"] = world.objects["result"].pk
    if isinstance(serializer, AssignInput):
        from apps.events.judging.round_workflow import assign
        from tests.census.adapters.d02_workflow_worlds import envelope
        round_, event = world.objects["judging_round"], world.objects["event"]
        facts.update(judge_role_assignment_ids=[row.pk for row in world.objects["judges"]],
                     dry_run=False, seed="d02-replay")
        preview = assign(event.pk, round_.pk, actor=world.actor,
                         data=envelope(round_.version, **{**facts, "dry_run": True}))
        facts["plan_fingerprint"] = preview["plan_fingerprint"]
    if label in {"ResultsUnpublish", "ResultsSendEmail"}:
        facts["expected_version"] = world.objects["result"].version
    return facts

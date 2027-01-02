"""D02 family lane C3: judge scoring/ranking, prize fulfilment and help-type edits (static, seeded via real rows).

``HOOKS`` prepare state after the default seed; ``VALUES`` supply body facts only the prepared state knows.
"""
from django.utils import timezone

ADMIN = "/api/v1/admin/events/<int:pk>/"
SCORE = ADMIN + "judge-assignments/<int:assignment_id>/score/"
RANK = ADMIN + "judge-assignments/<int:assignment_id>/rank/"
FULFIL = ADMIN + "prize-awards/<int:award_id>/fulfil/"
HELP_TYPE = ADMIN + "help-types/<int:type_id>/"


def _mine(world):
    row = world.objects["judge_assignment"]
    row.refresh_from_db()
    return row


def _score_values(world, operation, serializer, bindings):
    row = _mine(world)
    keys = list(row.round.criteria.values_list("key", flat=True))
    return {"expected_version": row.version, "scores": {key: 4 for key in keys or ["quality"]},
            "notes": "D02 reviewed score", "submit": True}


def _rank_values(world, operation, serializer, bindings):
    from apps.events.judging.models_scoring import JudgeAssignment
    row = _mine(world)
    batch = JudgeAssignment.objects.filter(round=row.round, judge_role_assignment_id=row.judge_role_assignment_id,
                                           batch=row.batch, state="assigned").order_by("pk")
    snapshots = [item.submission_snapshot_id for item in batch]
    return {"expected_version": row.version, "ordered_top3": snapshots[:3]}


def fulfil_world(world, operation, actor):
    """A cash prize is paid as a payout; fulfilment records a non-cash prize, so the prize becomes an item."""
    prize = world.objects["prize"]
    prize.refresh_from_db()
    if prize.kind != "item":
        prize.kind, prize.amount_per_winner, prize.value_text = "item", None, "D02 hardware kit"
        prize.save(update_fields=["kind", "amount_per_winner", "value_text"])


def _fulfil_values(world, operation, serializer, bindings):
    return {"method": "handed_over", "reference": "D02-HANDOVER", "note": "D02 handed over",
            "happened_on": timezone.localdate().isoformat()}


def _help_type_values(world, operation, serializer, bindings):
    # A category key is immutable once created; the edit must resend the stored key.
    if "type_id" not in bindings:
        return {}
    row = world.objects["help_type"]
    row.refresh_from_db()
    return {"key": row.key, "expected_version": row.version}


HOOKS = {FULFIL: fulfil_world}
VALUES = {SCORE: _score_values, RANK: _rank_values, FULFIL: _fulfil_values, HELP_TYPE: _help_type_values}

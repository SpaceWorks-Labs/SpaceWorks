"""D07 result evidence is the output of real scoring and finalization."""


def judging_rows(world):
    from tests.census.adapters.d02_judging_world import judging
    from tests.census.adapters.d07_workflow_rows import programme_rows
    from tests.census.adapters.serializer_factory_D06 import World

    rows = programme_rows(world)
    if "events.EventResultRevision" not in rows:
        # The shared builder writes a prize, eligible submission, three approved
        # judges, assignment preview/apply, submitted scores and a finalized
        # round. finalize() alone computes aggregates and their canonical hash.
        # D02 keeps a list of judge roles in its working map. D07's retained-row
        # write guard snapshots EVERY value as an ORM row; keep that list local.
        scratch = World(space=world.space, actor=world.actor, objects=dict(rows))
        judging(scratch, published=False)
        rows.update({name: row for name, row in scratch.objects.items() if hasattr(row, "_meta")})
        result, round_ = rows["result"], rows["judging_round"]
        rows.update({"events.EventResultRevision": result, "events.JudgingRound": round_,
            "events.EventResultRound": result.rounds.get(round=round_),
            "events.EventAward": rows["award"], "events.HackathonPrize": rows["prize"]})
        # Three assignments are real; never choose one arbitrarily for an
        # opaque selector. The named first judge is an explicit fixture fact.
        from apps.events.judging.models_scoring import JudgeAssignment
        rows["events.JudgeAssignment"] = JudgeAssignment.objects.get(
            round=round_, judge_role_assignment=scratch.objects["judges"][0])
        for name in ("submission", "snapshot", "stage"):
            row = rows[name]
            rows[row._meta.label] = row
    return rows

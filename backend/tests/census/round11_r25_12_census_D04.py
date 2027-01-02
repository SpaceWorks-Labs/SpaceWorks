"""Round 25 shard 12 (decisions 627, 760): hackathon STAGE plan rules and stage deadline calendar entries, New York space.

* ``submissions.stage_rules.check_plan``          deadlines are compared as instants: ``deadline <= opens_at`` refused, a deadline after ``event.ends_at`` refused (AT the end is accepted),
                                                  ``deadline <= previous deadline`` refused (``invalid_stage`` with the typed reason); no clock is read
* ``submissions.stage_public.add_stage_deadlines`` one entry per stage ending AT its deadline and starting exactly 15 ELAPSED minutes earlier (never a wall-clock subtraction); a stage without a deadline
                                                  falls back to the event end
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.round11_r23_world_cx_census_D04 import cx_world, probes
from tests.census.scenarios_census_D04 import EDGE, key

_S = "events.submissions."


def check_plan(scenario, patch):
    from apps.events.submissions.errors import SubmissionError
    from apps.events.submissions.stage_rules import check_plan as run
    end = scenario.bounds[1]
    event = NS(ends_at=end)
    open_ = end - timedelta(days=2)
    cases = (
        ([{"deadline": end, "opens_at": open_}], None),
        ([{"deadline": end + EDGE, "opens_at": open_}], "deadline_after_event"),
        ([{"deadline": open_, "opens_at": open_}], "deadline_before_opening"),
        ([{"deadline": open_ + EDGE, "opens_at": open_}], None),
        ([{"deadline": end - EDGE}, {"deadline": end}], None),
        ([{"deadline": end - EDGE}, {"deadline": end - EDGE}], "deadlines_out_of_order"),
        ([{"deadline": end}, {"deadline": end - EDGE}], "deadlines_out_of_order"),
    )
    for stages, reason in cases:
        try:
            assert run(event, stages) is stages
            got = None
        except SubmissionError as error:
            assert (error.code, error.status) == ("invalid_stage", 400), (scenario.name, stages)
            got = error.extra["reason"] if hasattr(error, "extra") else error.detail.get("reason")
        assert got == reason, (scenario.name, stages, got)


def stage_deadlines(scenario, patch):
    from apps.events.models import Event
    from apps.events.submissions.models_stages import SubmissionStage
    from apps.events.submissions.stage_public import add_stage_deadlines
    with cx_world(scenario, patch) as w:
        SubmissionStage.objects.filter(event=w.event).delete()
        Event.objects.filter(pk=w.event.pk).update(ends_at=w.end + timedelta(days=30))
        w.event.refresh_from_db()
        edges = probes(scenario)[1]
        for position, at in enumerate(edges, 1):
            SubmissionStage.objects.create(event=w.event, position=position, name=f"Stage {position}", deadline=at)
        SubmissionStage.objects.create(event=w.event, position=4, name="Open ended")
        seen = []

        class Component:
            pass

        calendar = NS(add_component=lambda component: seen.append(component))
        add_stage_deadlines(calendar, w.event, component_class=Component, utc=lambda value: value,
                            add_common=lambda component, **fields: component.__dict__.update(fields))
        windows = [(row.starts_at, row.ends_at) for row in seen]
        want = [(at - timedelta(minutes=15), at) for at in edges] + [(w.event.ends_at - timedelta(minutes=15), w.event.ends_at)]
        assert windows == want, (scenario.name, windows)


CASES = {
    key(_S + "stage_rules", "check_plan"): check_plan,
    key(_S + "stage_public", "add_stage_deadlines"): stage_deadlines,
}
DATABASE_CASES = {key(_S + "stage_public", "add_stage_deadlines")}

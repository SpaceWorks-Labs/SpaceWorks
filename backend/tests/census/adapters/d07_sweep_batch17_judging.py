"""Live results, pairwise judging, and sponsor-track projections."""
from types import SimpleNamespace
from uuid import uuid4

from tests.census.adapters.d02_workflow_worlds import envelope, submission
from tests.census.adapters.d07_sweep_batch16_judging import scoring_control, transition
from tests.census.adapters.d07_sweep_batch16_programme import approved_role, participant_team, programme


PAIRWISE = {("pairwise-rounds-list", "GET"), ("pairwise-state", "GET")}
RESULTS = {("results-" + action, "POST") for action in ("correct", "finalize", "preview", "publish")}
SPONSOR = ("sponsors-submissions", "GET")
OPTIONS = ("programme-options", "PATCH")
PRIZE = ("prizes-list", "POST")
CASES = PAIRWISE | RESULTS | {SPONSOR, OPTIONS, PRIZE}
PRIZE_INPUT = {"name": "D07 judged cash prize", "kind": "cash", "amount_per_winner": "10.00"}


def submission_for(world, event, team, **selection):
    # 1290 sweep: seal the participant's real prize or track selection before freezing and triaging the project; backend/apps/events/submissions/workflow.py:64-119 and backend/apps/events/judging/results_workflow.py:78-102
    from apps.events.submissions.workflow import command

    project = SimpleNamespace(space=world.space, actor=world.actor, objects={"event": event, "hackathon_team": team})
    if selection:
        submission(project, submitted=False, team_actor=team.leader)
        draft = project.objects["submission"]
        command(actor=team.leader, event_id=event.pk, team_id=team.pk, operation_id=str(uuid4()),
                expected_version=draft.version, action="save", data=selection)
        draft.refresh_from_db()
    submission(project, team_actor=team.leader)
    return project


def project_world(world):
    event, config = programme(world)
    return submission_for(world, event, participant_team(world, event, config))


def save_prize(world, event):
    from apps.events.judging.definitions_workflow import save_definition
    from apps.events.judging.models_definitions import HackathonPrize

    values = save_definition(event.pk, actor=world.actor, kind="prizes", data=envelope(**PRIZE_INPUT))
    return HackathonPrize.objects.get(pk=values["id"])


def pairwise_control(case, world, actor):
    # 1290 sweep: open a pairwise round over a real project and bind the caller's own judge cursor; backend/apps/events/judging/views_pairwise.py:18-61 and round_workflow.py:46-79
    from apps.events.judging.definitions_workflow import save_definition
    from apps.events.judging.models_definitions import JudgingRound
    from apps.events.judging.models_pairwise import JudgePairwiseCursor

    project = project_world(world)
    event = project.objects["event"]
    judge = approved_role(world, event, actor, "judge")
    values = save_definition(event.pk, actor=world.actor, kind="judging-rounds",
                             data=envelope(key="d07-pairwise", mode="pairwise"))
    round_ = JudgingRound.objects.get(pk=values["id"])
    transition(world, round_, "open")
    cursor = JudgePairwiseCursor.objects.get(round=round_, judge_id=judge.pk)
    bindings = {"pk": event.pk}
    if case == ("pairwise-state", "GET"):
        bindings["round_id"] = round_.pk
    return bindings, None, None, (cursor, project.objects["snapshot"])


def results_control(case, world):
    # 1290 sweep: distinguish the scoped preview round, first finalization, revision correction and unpublished result; backend/apps/events/judging/results_workflow.py:19-75,112-154
    from apps.events.judging import results_workflow

    project = project_world(world)
    event, snapshot = project.objects["event"], project.objects["snapshot"]
    round_ = scoring_control(case, world, world.actor, event, snapshot)
    bindings = {"pk": event.pk}
    if case[0] == "results-preview":
        return bindings, envelope(round_ids=[round_.pk]), None, (round_, snapshot)  # the preview now takes the command envelope
    values = {"round_ids": [round_.pk], "integrity_reviewed": True}
    if case[0] == "results-finalize":
        return bindings, envelope(**values), None, event
    result = results_workflow.finalize(event.pk, actor=world.actor, data=envelope(**values))
    if case[0] == "results-correct":
        return bindings, envelope(result["version"], **values, reason="D07 reviewed scoring correction"), None, result
    return bindings, envelope(result["version"], result_revision_id=result["id"]), None, result


def sponsor_control(world):
    # 1290 sweep: seed a live sponsor representative's scoped entitlement and a snapshot on its exact track; backend/apps/events/judging/sponsors.py:10-54 and provider_values.py:112-116
    from django.apps import apps
    from apps.events.judging.definitions_workflow import save_definition
    from apps.events.models import HackathonTrack

    event, config = programme(world)
    values = save_definition(event.pk, actor=world.actor, kind="tracks", data=envelope(name="D07 sponsor track"))
    track = HackathonTrack.objects.get(pk=values["id"])
    team = participant_team(world, event, config)
    project = submission_for(world, event, team, track_ids=[track.pk])
    snapshot = project.objects["snapshot"]
    tenant = {"event": event, "makerspace": world.space}
    sponsor = apps.get_model("events", "EventSponsor").objects.create(**tenant, label="D07 sponsor")
    apps.get_model("events", "EventSponsorTrack").objects.create(**tenant, sponsor=sponsor, track=track)
    role = apps.get_model("events", "EventRoleAssignment").objects.create(**tenant, member=world.actor,
        role="sponsor_rep", sponsor=sponsor, state="approved", approved_by=world.actor, track_ids=[track.pk])
    grant = apps.get_model("events", "EventStaffGrant").objects.create(**tenant, user=world.actor,
        granted_by=world.actor, permissions=["view_sponsor_track"])
    apps.get_model("events", "EventGrantEntitlement").objects.create(**tenant, grant=grant,
        source_kind="role", role_assignment=role, permissions=["view_sponsor_track"],
        track_ids=[track.pk], created_by=world.actor)
    return {"pk": event.pk, "sponsor_id": sponsor.pk}, None, None, (snapshot, track)


def control(case, world, actor):
    if case in PAIRWISE:
        return pairwise_control(case, world, actor)
    if case in RESULTS:
        return results_control(case, world)
    if case == SPONSOR:
        return sponsor_control(world)
    # 1290 sweep: start both creation and unset programme options at version zero; backend/apps/events/judging/definitions_workflow.py:15-32 and options.py:61-95
    event, _config = programme(world)
    return {"pk": event.pk}, envelope(**(PRIZE_INPUT if case == PRIZE else {"results_email": True})), None, event


def assert_control(case, data, witness):
    # 1290 sweep: match the caller's own cursor, result revision or entitled snapshot in each successful response; backend/apps/events/judging/views_pairwise.py:18-61, views_results.py:14-71 and views_sponsors.py:37-45
    if case in PAIRWISE:
        cursor, snapshot = witness
        row, = data["results"] if case[0].endswith("-list") else [data]
        assert (row["round_id"], row["event_id"], row["version"]) == (
            cursor.round_id, cursor.round.event_id, cursor.version)
        assert (row["previous"], row["current"]["snapshot_id"], row["compared"], row["remaining"],
                row["allowed_actions"]) == (None, snapshot.pk, 0, 0, ["next", "skip", "recuse"])
    elif case[0] == "results-preview":
        round_, snapshot = witness
        assert data["event_id"] == round_.event_id
        row, = data["rounds"]
        assert row["id"] == round_.pk
        assert [result["snapshot_id"] for result in row["rows"]] == [snapshot.pk]
    elif case[0] in {"results-correct", "results-publish"}:
        assert data["event_id"] == witness["event_id"]
        if case[0] == "results-correct":
            assert (data["version"], data["state"]) == (witness["version"] + 1, "finalized")
            assert data["id"] != witness["id"]
        else:
            assert (data["id"], data["version"], data["state"]) == (witness["id"], witness["version"], "published")
    elif case == SPONSOR:
        snapshot, track = witness
        assert [(row["snapshot_id"], row["track_ids"], row["resumes"]) for row in data["results"]] == [
            (snapshot.pk, [track.pk], [])]
    else:
        assert data["id"] > 0 and (data["event_id"], data["version"]) == (witness.pk, 1)
        if case == PRIZE:
            assert data["allowed_actions"] == []
        elif case == OPTIONS:
            assert data["results_email"] is True
        else:
            assert data["state"] == "finalized"

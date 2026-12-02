"""Real judging publish path closes the result/award/submission pointer cycle."""
from uuid import uuid4

from tests.census.adapters.d02_workflow_worlds import envelope, submission


def judging(world, *, finalized=True, published=True, round_state="finalized", as_judge=False, mode="weighted_1_5"):
    from apps.events.contributions.management_workflow import save_role
    from apps.events.contributions.role_workflow import transition as role_transition
    from apps.events.contributions.role_workflow import edit as role_edit
    from tests.census.adapters.d02_contribution_world import role_payload
    from apps.events.contributions.models_roles import EventRoleAssignment
    from apps.events.judging.definitions_workflow import save_definition
    from apps.events.judging.round_workflow import transition, assign
    from apps.events.judging.scoring_workflow import score
    from apps.events.judging.results_workflow import finalize, publish
    from apps.events.judging.models_definitions import HackathonPrize, JudgingRound
    from apps.events.judging.models_scoring import JudgeAssignment
    from apps.events.judging.models_results import EventResultRevision
    from apps.events.submissions.workflow import command
    from tests.events.checkin_helpers import make_member

    if "judging_round" in world.objects:
        return
    event, actor, team = world.objects["event"], world.actor, world.objects["hackathon_team"]
    team_actor = actor
    if as_judge:
        # next-project/score/rank act as the REQUEST USER, who must be a judge and not on the project's team
        # (eligible() drops a judge inside snapshot.member_ids), so a peer leads the judged team.
        from apps.events.hackathons import team_workflow
        from tests.census.adapters.d02_team_world import _confirmed_peer
        team_actor = _confirmed_peer(world, "judged")
        team = team_workflow.create(event_id=event.pk, actor=team_actor, data=envelope(name="D02 judged team"))
    prize_data = save_definition(event.pk, actor=actor, kind="prizes", data=envelope(
        name="D02 reviewed prize", kind="cash", amount_per_winner="12.50"))
    prize = HackathonPrize.objects.get(pk=prize_data["id"])
    submission(world, submitted=False, team=team, team_actor=team_actor)
    project = world.objects["submission"]
    command(actor=team_actor, event_id=event.pk, team_id=team.pk, operation_id=str(uuid4()),
            expected_version=project.version, action="save", data={"prize_ids": [prize.pk]})
    project.refresh_from_db()
    submission(world, team=team, team_actor=team_actor)
    snapshot = world.objects["snapshot"]
    if mode == "pairwise" and as_judge:
        # A pairwise comparison needs TWO live projects: a second team (a peer leads it) submits and is triaged (round 14 lane D).
        from apps.events.hackathons import team_workflow as workflow2
        from tests.census.adapters.d02_team_world import _confirmed_peer as peer_of
        from tests.census.adapters.serializer_factory_D06 import World as World2
        peer2 = peer_of(world, "judged2")
        team2 = workflow2.create(event_id=event.pk, actor=peer2, data=envelope(name="D02 judged team 2"))
        submission(World2(space=world.space, actor=world.actor, objects={"event": event, "hackathon_team": team2}),
                   team=team2, team_actor=peer2)
    rubric = {"criteria": [{"key": "quality", "label": "Quality", "weight": "1",
                            "anchors": {str(n): str(n) for n in range(1, 6)}}]} if mode == "weighted_1_5" else {}
    round_data = save_definition(event.pk, actor=actor, kind="judging-rounds", data=envelope(
        key="d02-" + mode.replace("_", "-"), mode=mode, **rubric))
    round_ = JudgingRound.objects.get(pk=round_data["id"])
    world.objects.update(judging_round=round_, round=round_, prize=prize)
    if round_state == "draft":
        return
    if mode != "pairwise":  # a pairwise round opens AFTER its judges exist: opening seeds each judge's cursor (round 14 lane D)
        transition(event.pk, round_.pk, actor=actor, action="open", data=envelope(round_.version))
        round_.refresh_from_db()
    judges = []
    # As the request user the actor judges too; two peers keep every judge inside the 3-view target.
    people = ([actor] if as_judge else []) + [
        make_member(world.space, username="d02-judge-" + str(index)) for index in range(2 if as_judge else 3)]
    for person in people:
        role = save_role(actor=actor, event_id=event.pk, payload=envelope(member_id=person.pk, role="judge")).row
        role_edit(actor=person, event_id=event.pk, assignment_id=role.pk,
                  payload=role_payload(event, role.version), submit=True)
        role.refresh_from_db()
        from apps.events.hackathons.admission_models import HackathonConfig
        config = HackathonConfig.objects.filter(event=event).first()
        # Name the consent facts if the real approval guard refuses (round-8 coc_required).
        assert config is None or role.consent_revision == config.coc_revision, {
            "role_state": role.state, "role_consent": role.consent_revision,
            "config_coc": getattr(config, "coc_revision", None)}
        role_transition(actor=actor, event_id=event.pk, assignment_id=role.pk,
                        payload=envelope(role.version), action="approve")
        judges.append(EventRoleAssignment.objects.get(pk=role.pk))
    world.objects["judges"] = judges
    if mode == "pairwise":  # no batch to plan: each judge's next project is picked as they judge
        transition(event.pk, round_.pk, actor=actor, action="open", data=envelope(round_.version))
        round_.refresh_from_db()
        return
    planned = assign(event.pk, round_.pk, actor=actor, data=envelope(round_.version,
        judge_role_assignment_ids=[role.pk for role in judges], dry_run=True, seed="d02"))
    assign(event.pk, round_.pk, actor=actor, data=envelope(round_.version,
        judge_role_assignment_ids=[role.pk for role in judges], dry_run=False, seed="d02",
        plan_fingerprint=planned["plan_fingerprint"]))
    round_.refresh_from_db()
    if as_judge:
        mine = JudgeAssignment.objects.filter(round=round_, judge_role_assignment=judges[0]).order_by("pk").first()
        world.objects.update(assignment=mine, judge_assignment=mine)
    if round_state == "open":
        return
    for role in judges:
        assignment = JudgeAssignment.objects.get(round=round_, judge_role_assignment=role)
        score(event.pk, assignment.pk, actor=role.member,
              data=envelope(assignment.version, scores={"quality": 4}, notes="D02 completed review", submit=True))
    round_.refresh_from_db()
    transition(event.pk, round_.pk, actor=actor, action="close", data=envelope(round_.version))
    round_.refresh_from_db()
    if round_state == "closed":
        return
    transition(event.pk, round_.pk, actor=actor, action="finalize", data=envelope(round_.version))
    round_.refresh_from_db()
    if finalized:
        result_data = finalize(event.pk, actor=actor, data=envelope(round_ids=[round_.pk], integrity_reviewed=True,
            awards=[{"prize_id": prize.pk, "snapshot_id": snapshot.pk, "rank": 1, "public_requested": False}]))
        result = EventResultRevision.objects.get(pk=result_data["id"])
        world.objects.update(result=result, award=result.awards.get(prize=prize))
        if published:
            publish(event.pk, actor=actor, data=envelope(result.version, result_revision_id=result.pk))
            world.objects["announcement"] = result.announcement
    event.refresh_from_db()

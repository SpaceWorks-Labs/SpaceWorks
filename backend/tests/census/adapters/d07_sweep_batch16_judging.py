"""State for judging, finalists and the public gallery, built by their writers."""
from types import SimpleNamespace

from tests.census.adapters.d02_workflow_worlds import envelope, submission
from tests.census.adapters.d07_sweep_batch06_events import member
from tests.census.adapters.d07_sweep_batch16_programme import approved_role, participant_team, programme


CREATE = ("judging-rounds-list", "POST")
ASSIGN = ("judging-rounds-assign", "POST")
CLOSE = ("judging-rounds-close", "POST")
FINALIZE = ("judging-rounds-finalize", "POST")
NEXT = ("judging-rounds-next-project", "POST")
LIST = ("judge-assignments-list", "GET")
ACTOR_CASES = {LIST, NEXT}
FINALISTS = {("finalists-preview", "GET"), ("finalists-apply", "POST"), ("finalists-publish", "POST")}
GALLERY = {("gallery-" + action, "POST") for action in ("publish", "amend", "correct-result")}
CASES = {CREATE, ASSIGN, CLOSE, FINALIZE} | ACTOR_CASES | FINALISTS | GALLERY


def round_input(key):
    return envelope(key=key, mode="weighted_1_5", criteria=[{
        "key": "quality", "label": "Quality", "weight": "1",
        "anchors": {str(score): f"Level {score}" for score in range(1, 6)}}])


def draft_round(world, event, key):
    from apps.events.judging.definitions_workflow import save_definition
    from apps.events.judging.models_definitions import JudgingRound

    result = save_definition(event.pk, actor=world.actor, kind="judging-rounds", data=round_input(key))
    return JudgingRound.objects.get(pk=result["id"])


def transition(world, round_, action):
    from apps.events.judging.round_workflow import transition as write

    write(round_.event_id, round_.pk, actor=world.actor, action=action, data=envelope(round_.version))
    round_.refresh_from_db()


def scoring_control(case, world, actor, event, snapshot):
    # 1290 sweep: open a round over the frozen project, register the real panel, and obtain the current assignment plan; backend/apps/events/judging/round_workflow.py:20-43,74-186
    from apps.events.judging.models_scoring import JudgeAssignment
    from apps.events.judging.round_workflow import assign
    from apps.events.judging.scoring_workflow import score

    round_ = draft_round(world, event, "d07-qualifying-round")
    transition(world, round_, "open")
    panel = [actor, member(world, "judge"), member(world, "judge")]
    judges = [approved_role(world, event, person, "judge") for person in panel]
    body = envelope(round_.version, judge_role_assignment_ids=[row.pk for row in judges], seed="d07-judges",
                    dry_run=True)
    plan = assign(event.pk, round_.pk, actor=world.actor, data=body)
    expected_pairs = {row.pk for row in judges}
    assert {(pair["snapshot_id"], pair["judge_role_assignment_id"]) for pair in plan["pairs"]} == {
        (snapshot.pk, judge_id) for judge_id in expected_pairs}
    body = envelope(round_.version, judge_role_assignment_ids=body["judge_role_assignment_ids"], seed=body["seed"],
                    dry_run=False, plan_fingerprint=plan["plan_fingerprint"])
    bindings = {"round_id": round_.pk}
    if case == ASSIGN:
        return bindings, body, None, (round_, plan)
    assign(event.pk, round_.pk, actor=world.actor, data=body)
    round_.refresh_from_db()
    if case in ACTOR_CASES:
        mine = JudgeAssignment.objects.get(round=round_, judge_role_assignment=judges[0])
        return ({}, None, None, mine) if case == LIST else (bindings, envelope(), None, mine)
    if case == CLOSE:
        return bindings, envelope(round_.version), None, round_
    for judge in judges:
        assignment = JudgeAssignment.objects.get(round=round_, judge_role_assignment=judge)
        score(event.pk, assignment.pk, actor=judge.member, data=envelope(assignment.version, scores={"quality": 4}))
    round_.refresh_from_db()
    transition(world, round_, "close")
    if case == FINALIZE:
        return bindings, envelope(round_.version), None, round_
    transition(world, round_, "finalize")
    return round_


def finalists_control(case, world, event, snapshot):
    # 1290 sweep: use a finalized source, draft target and freshly calculated fingerprint; backend/apps/events/judging/finalists.py:36-143 and views_l21b.py:23-62
    from apps.encryption.events_admission import strict_scope
    from apps.events.judging import finalists

    source = scoring_control(case, world, world.actor, event, snapshot)
    target = draft_round(world, event, "d07-final-round")
    selection = {"source_round_id": source.pk, "target_round_id": target.pk, "selection": "top_n", "top_n": 1}
    with strict_scope(fresh=True, request=True):
        plan = finalists.preview(event.pk, actor=world.actor, params=selection)
    assert [(row["snapshot_id"], row["source_rank"]) for row in plan["finalists"]] == [(snapshot.pk, 1)]
    if case[1] == "GET":
        return {}, None, selection, plan
    body = envelope(target.version, **selection, fingerprint=plan["fingerprint"])
    if case[0] == "finalists-apply":
        return {}, body, None, plan
    advance = finalists.apply(event.pk, actor=world.actor, data=body)
    target.refresh_from_db()
    return {}, envelope(target.version, advance_id=advance["id"]), None, (advance["id"], target)


def gallery_control(case, world, event, team, snapshot):
    # 1290 sweep: publish only explicitly consented frozen work, then amend a real publication or bind a finalized result; backend/apps/events/submissions/gallery_consent_workflow.py:72-103 and gallery_workflow.py:56-136
    from apps.events.judging import results_workflow
    from apps.events.submissions import gallery_consent_workflow, gallery_workflow
    from apps.events.submissions.gallery_models import GalleryPublication

    gallery_consent_workflow.grant(event.pk, team.pk, actor=team.leader,
        data=envelope(snapshot_id=snapshot.pk, metadata_public=True, consent=True))
    body = envelope(snapshot_ids=[snapshot.pk])
    if case[0] == "gallery-publish":
        return {}, body, None, event
    result = gallery_workflow.publish(event.pk, actor=world.actor, data=body)
    publication = GalleryPublication.objects.get(pk=result["id"])
    if case[0] == "gallery-amend":
        entry = publication.entries.get(snapshot_id=snapshot.pk)
        return {}, envelope(publication.version, snapshot_id=snapshot.pk, reason="D07 reviewed update"), None, entry
    round_ = scoring_control(case, world, world.actor, event, snapshot)
    revision = results_workflow.finalize(event.pk, actor=world.actor,
        data=envelope(round_ids=[round_.pk], integrity_reviewed=True))
    return {}, envelope(publication.version, result_revision_id=revision["id"], reason="D07 finalized result"), None, publication


def control(case, world, actor):
    event, config = programme(world)
    if case == CREATE:
        return {"pk": event.pk}, round_input("d07-new-round"), None, event
    team = participant_team(world, event, config)
    scratch = SimpleNamespace(actor=world.actor, objects={"event": event, "hackathon_team": team})
    submission(scratch, team_actor=team.leader)
    snapshot = scratch.objects["snapshot"]
    if case in FINALISTS:
        bindings, body, query, witness = finalists_control(case, world, event, snapshot)
    elif case in GALLERY:
        bindings, body, query, witness = gallery_control(case, world, event, team, snapshot)
    else:
        bindings, body, query, witness = scoring_control(case, world, actor, event, snapshot)
    return {"pk": event.pk, **bindings}, body, query, witness


def assert_control(case, response, witness):
    data = response.data
    if case == LIST:
        assert (data["count"], data["next"], data["previous"]) == (1, None, None)
        assert data["state_counts"] == {"assigned": 1, "scored": 0, "skipped": 0, "recused": 0, "invalidated": 0}
        row, = data["results"]
        assert (row["id"], row["round_id"], row["snapshot_id"], row["version"], row["state"]) == (
            witness.pk, witness.round_id, witness.submission_snapshot_id, witness.version, "assigned")
    elif case == NEXT:
        assert data == {"assignment_id": witness.pk, "snapshot_id": witness.submission_snapshot_id,
                        "reason": "fewest_reviews"}
    elif case == ASSIGN:
        round_, plan = witness
        assert (data["id"], data["version"], data["state"]) == (round_.pk, round_.version + 1, "open")
        assert (data["pairs"], data["plan_fingerprint"], data["coverage_complete"]) == (
            plan["pairs"], plan["plan_fingerprint"], True)
    elif case == CREATE:
        assert data["id"] > 0 and (data["event_id"], data["state"], data["version"]) == (witness.pk, "draft", 1)
    elif case in {CLOSE, FINALIZE}:
        assert (data["id"], data["version"], data["state"]) == (
            witness.pk, witness.version + 1, "closed" if case == CLOSE else "finalized")
    elif case[0] == "finalists-publish":
        advance_id, target = witness
        assert data == {"id": advance_id, "event_id": target.event_id, "version": target.version,
                        "state": "published", "allowed_actions": []}
    elif case in FINALISTS:
        assert data == witness
    elif case[0] == "gallery-publish":
        assert data["id"] > 0 and (data["event_id"], data["version"], data["state"], data["count"]) == (
            witness.pk, 1, "published", 1)
    else:
        publication = witness.publication if case[0] == "gallery-amend" else witness
        assert (data["id"], data["event_id"], data["version"], data["state"]) == (
            publication.pk, publication.event_id, publication.version + 1, "published")
        if case[0] == "gallery-amend":
            assert data["entry_id"] > witness.pk

"""Mentor Desk controls with a real team, on-shift mentors, leases and visits."""
from tests.census.adapters.d02_workflow_worlds import envelope
from tests.census.adapters.d07_sweep_batch06_events import member, new_event
from tests.census.adapters.d07_sweep_batch16_programme import approved_role, participant_team, programme


HELP_STATES = {"assign": "claimed", "claim": "claimed", "collection": "open", "release": "open",
               "renew": "claimed", "reopen": "open", "resolve": "resolved"}
HELP = {("help-" + action, "POST") for action in HELP_STATES}
CATEGORY = ("help-types-list", "POST")
CATEGORY_FIELDS = {"key": "d07-hardware", "label": "Hardware help"}
ALERTS = {("mentor-alert-routes", method) for method in ("GET", "PUT")}
ASSIGNMENTS = {("mentor-assignments-" + action, "POST") for action in ("list", "assign", "preview")}
MUTE = ("mentor-attention-mute", "POST")
CONFLICT = ("mentor-conflicts", "POST")
PROFILE = ("mentor-profiles", "PATCH")
NOMINATION = ("mentor-rounds-nominations", "POST")
ROUNDS = {("mentor-rounds-" + action, "POST") for action in ("list", "close", "skip")} | {NOMINATION}
# 1290 sweep: give each admitted mentor their own versioned visit and lease; backend/apps/events/mentoring/round_workflow.py:60-116
VISITS = {("mentor-rounds-teams-" + action, "POST") for action in ("claim", "heartbeat", "release", "submit")}
ACTOR_CASES = {("help-" + action, "POST") for action in ("claim", "collection", "renew")} | {NOMINATION} | VISITS
CASES = HELP | {CATEGORY, MUTE, CONFLICT, PROFILE} | ALERTS | ASSIGNMENTS | ROUNDS | VISITS


def mentor_profile(world, event, person):
    # 1290 sweep: the approved role needs an on-shift profile covering this event; backend/apps/events/mentoring/policy.py:30-39 and configuration_workflow.py:19-55
    from apps.events.mentoring import configuration_workflow
    from apps.events.mentoring.models_queue import MentorProfile

    role = approved_role(world, event, person, "mentor")
    profile = MentorProfile.objects.get(assignment=role)
    return configuration_workflow.save_profile(actor=world.actor, event_id=event.pk, assignment_id=role.pk,
        payload=envelope(profile.version, availability=[{"starts_at": event.starts_at.isoformat(),
                                                         "ends_at": event.ends_at.isoformat()}])).row


def help_control(case, world, event, profile, team):
    # 1290 sweep: use the eligible team, current queue state, assignee and live generation-fenced claim; backend/apps/events/mentoring/views_help.py:49-69,149-201 and help_workflow.py:67-196
    from apps.events.mentoring import configuration_workflow, help_workflow

    category = configuration_workflow.save_help_type(actor=world.actor, event_id=event.pk,
                                                     payload=envelope(**CATEGORY_FIELDS)).row
    new = envelope(team_id=team.pk, type_key=category.key, summary="D07 equipment question")
    action = case[0].removeprefix("help-")
    if action == "collection":
        return {}, new, category
    row = help_workflow.create(actor=team.leader, event_id=event.pk, payload=new).row
    target = {"help_id": row.pk}
    assign = {"mentor_assignment_id": profile.assignment_id, "reason": "D07 bench support"}
    if action == "assign":
        return target, envelope(row.version, **assign), row
    if action == "claim":
        return target, envelope(row.version), row
    row = help_workflow.command(actor=world.actor, event_id=event.pk, help_id=row.pk, action="assign",
                                payload=envelope(row.version, **assign)).row
    if action == "renew":
        return target, envelope(row.version, claim_uuid=str(row.claim_uuid), claim_generation=row.claim_generation), row
    if action == "release":
        return target, envelope(row.version), row
    resolution = {"resolution_note": "D07 bench question answered"}
    if action == "resolve":
        return target, envelope(row.version, **resolution), row
    row = help_workflow.command(actor=world.actor, event_id=event.pk, help_id=row.pk, action="resolve",
                                payload=envelope(row.version, **resolution)).row
    return target, envelope(row.version, reason="D07 follow-up requested"), row


def round_control(case, world, actor, event, team=None):
    # 1290 sweep: use an in-event round window, live version and a completed visit by the nominating mentor; backend/apps/events/mentoring/round_management.py:17-54, round_workflow.py:23-116 and configuration_workflow.py:126-139
    from apps.events.mentoring import round_management, round_workflow

    command = envelope(index=1, key="d07-visit", label="Workshop visits",
                       opens_at=event.starts_at, closes_at=event.ends_at)
    if case[0] == "mentor-rounds-list":
        return {}, {**command, "opens_at": event.starts_at.isoformat(), "closes_at": event.ends_at.isoformat()}, event
    round_ = round_management.save(actor=world.actor, event_id=event.pk, payload=command).row
    round_ = round_workflow.transition(actor=world.actor, event_id=event.pk, round_id=round_.pk,
                                       payload=envelope(round_.version), action="open").row
    bindings = {"round_id": round_.pk}
    if case != NOMINATION and case not in VISITS:
        return bindings, envelope(round_.version), round_
    # 1290 sweep: claim uses the round version, later commands use the caller's lease version, UUID and generation; backend/apps/events/mentoring/round_workflow.py:69-104
    if case == ("mentor-rounds-teams-claim", "POST"):
        return {**bindings, "team_id": team.pk}, envelope(round_.version), team
    visit = {"actor": actor, "event_id": event.pk, "round_id": round_.pk, "team_id": team.pk}
    lease = round_workflow.visit(**visit, payload=envelope(round_.version), action="claim").row
    payload = envelope(lease.version, lease_uuid=str(lease.lease_uuid), generation=lease.generation)
    if case in VISITS:
        if case[0].endswith("-submit"):
            payload["answers"] = {}
        return {**bindings, "team_id": team.pk}, payload, lease
    checkin = round_workflow.visit(**visit, action="submit", payload={**payload, "answers": {}}).row
    assert checkin.mentor.member_id == actor.pk and not checkin.away
    round_.refresh_from_db()
    return bindings, envelope(round_.version, team_id=team.pk), checkin


def alert_control(case, world):
    # 1290 sweep: back both room projections with an active, local destination and the real route writer; backend/apps/events/mentoring/views_chat_alerts.py:30-60 and chat_alerts.py:91-112
    from apps.events.mentoring.chat_alerts import set_routes
    from apps.integrations.models_destinations import NotificationDestination

    event = new_event(world)
    room = NotificationDestination.objects.create(makerspace=world.space, channel="telegram",
                                                  label="D07 mentor room", telegram_chat_id="-100129016")
    body = {"destination_ids": [room.pk]}
    if case[1] == "GET":
        set_routes(event, world.actor, body["destination_ids"])
        body = None
    return {"pk": event.pk}, body, None, room


def control(case, world, actor):
    if case in ALERTS:
        return alert_control(case, world)
    event, config = programme(world, running=True)
    selectors = {"pk": event.pk}
    if case == MUTE:
        # 1290 sweep: a new personal mute preference starts at version zero; backend/apps/events/mentoring/configuration_workflow.py:112-123
        return selectors, envelope(minutes=15), None, event
    if case == CATEGORY:
        # 1290 sweep: provide the required category key and label on a new item; backend/apps/events/mentoring/configuration_workflow.py:59-82
        return selectors, envelope(**CATEGORY_FIELDS), None, event
    if case in ROUNDS - {NOMINATION}:
        child, body, witness = round_control(case, world, actor, event)
        return {**selectors, **child}, body, None, witness
    profile = mentor_profile(world, event, actor if case in ACTOR_CASES else member(world, "mentor"))
    if case == PROFILE:
        return {**selectors, "assignment_id": profile.assignment_id}, envelope(profile.version, skills=["hardware"]), None, profile
    team = participant_team(world, event, config)
    if case in HELP:
        child, body, witness = help_control(case, world, event, profile, team)
    elif case == NOMINATION or case in VISITS:
        child, body, witness = round_control(case, world, actor, event, team)
    elif case == CONFLICT:
        # 1290 sweep: use a named, active local mentor and a separate eligible team; backend/apps/events/mentoring/configuration_workflow.py:85-109
        child, body, witness = {}, envelope(mentor_assignment_id=profile.assignment_id, team_id=team.pk,
            kind="affiliation", active=True, reason="D07 reviewed affiliation"), (profile, team)
    else:
        # 1290 sweep: bind the live event version and an eligible team to a real available mentor; backend/apps/events/mentoring/assignment_workflow.py:48-104
        event.refresh_from_db()
        child, body, witness = {}, envelope(event.version, mode="round_robin", team_ids=[team.pk]), (profile, team)
    return {**selectors, **child}, body, None, witness


def assert_help(case, data, witness):
    action = case[0].removeprefix("help-")
    assert data["state"] == HELP_STATES[action]
    if action == "collection":
        assert data["id"] > 0 and (data["event_id"], data["category"], data["origin"]) == (
            witness.event_id, witness.label, "mentor")
    else:
        assert (data["id"], data["event_id"], data["version"]) == (witness.pk, witness.event_id, witness.version + 1)
    if action == "renew":
        assert data["team_id"] == witness.team_id and data["claim_generation"] == witness.claim_generation
        assert data["claim_uuid"] is None and data["claim_expires_at"] >= witness.claim_expires_at


def assert_control(case, prepared, response, witness):
    data = response.data
    if case in HELP:
        assert_help(case, data, witness)
    elif case in ALERTS:
        assert data["destination_ids"] == [witness.pk]
        assert [row for row in data["rooms"] if row["id"] == witness.pk] == [
            {"id": witness.pk, "label": witness.label, "channel": "telegram", "is_active": True}]
    elif case in ASSIGNMENTS:
        profile, team = witness
        assert data["unsatisfied_team_ids"] == []
        row, = data["assignments"]
        assert (row["mentor_assignment_id"], row["team_id"]) == (profile.assignment_id, team.pk)
        if case[0] != "mentor-assignments-preview":
            state = "proposed" if case[0] == "mentor-assignments-list" else "active"
            assert (data["event_id"], str(data["run_id"]), data["state"], row["state"], row["version"]) == (
                team.event_id, prepared.body["operation_id"], "completed", state, 1)
    elif case == CONFLICT:
        profile, team = witness
        assert (data["event_id"], data["mentor_assignment_id"], data["team_id"], data["kind"], data["active"]) == (
            team.event_id, profile.assignment_id, team.pk, "affiliation", True)
    elif case == PROFILE:
        assert (data["id"], data["assignment_id"], data["version"], data["skills"]) == (
            witness.pk, witness.assignment_id, witness.version + 1, ["hardware"])
    elif case == NOMINATION:
        assert data["id"] > 0 and (data["event_id"], data["state"], data["version"]) == (witness.event_id, "recorded", 1)
    elif case in VISITS:
        # 1290 sweep: distinguish a new visit, a refreshed or expired lease, and a submitted check-in; backend/apps/events/mentoring/projections.py:55-58 and views_operations.py:113-144
        action = case[0].removeprefix("mentor-rounds-teams-")
        assert data["id"] > 0 and data["event_id"] == witness.event_id
        if action == "submit":
            assert data["version"] == 1
        else:
            assert (data["team_id"], data["round_id"], data["state"]) == (
                prepared.bindings["team_id"], prepared.bindings["round_id"],
                "expired" if action == "release" else "active")
            if action == "claim":
                assert (data["version"], data["generation"]) == (1, 1)
            else:
                assert (data["id"], data["version"], str(data["lease_uuid"]), data["generation"]) == (
                    witness.pk, witness.version + 1, str(witness.lease_uuid), witness.generation)
    elif case[0] in {"mentor-rounds-close", "mentor-rounds-skip"}:
        state = "closed" if case[0] == "mentor-rounds-close" else "skipped"
        assert (data["id"], data["state"], data["version"]) == (witness.pk, state, witness.version + 1)
    else:
        assert data["id"] > 0 and data["event_id"] == witness.pk
        if case == CATEGORY:
            assert (data["key"], data["label"], data["version"]) == (prepared.body["key"], prepared.body["label"], 1)
        elif case == MUTE:
            assert data["state"] == "muted" and data["muted_until"] is not None
        else:
            for field in ("index", "key", "label"):
                assert data[field] == prepared.body[field]
            assert (data["state"], data["version"]) == ("draft", 1)

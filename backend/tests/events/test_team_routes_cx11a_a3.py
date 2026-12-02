"""A3 participant team commands, retained roster/comments/invites and finder."""
import pytest
from django.apps import apps

from tests.events.checkin_helpers import make_member, register
from tests.events.programme.mentoring.helpers import led_team
from tests.events.route_helpers_cx11a_a3 import (
    audit, command, cycle, member_foreign, member_no_standing, model, prepare_admission, send, staff_world,
)
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
OPERATIONS = ("create", "list", "detail", "edit", "invite", "join-request", "accept", "decline-request",
              "leave", "lock", "cancel", "handover", "remove-member", "comments-get", "comments-post",
              "finder", "finder-me-get", "finder-me-patch")


def confirmed(event, member):
    registration = register(event, member)
    app, _ = model("HackathonApplication").objects.get_or_create(event=event, member=member)
    app.state, app.registration = "confirmed", registration
    app.save(update_fields=["state", "registration"])
    return app


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", OPERATIONS)
def test_team_command_retains_effect_and_replay_is_refused_before_receipts_off(operation, native):
    space, _, _, rows = staff_world(native)
    prepare_admission(rows)
    event, config = rows["event"], rows["config"]
    config.finder_enabled = True
    config.save(update_fields=["finder_enabled"])
    leader = make_member(space, username="a3-team-leader")
    peer = make_member(space, username="a3-team-peer")
    team = None if operation == "create" else led_team(event, leader, "A3 retained team")
    leader_app, peer_app = confirmed(event, leader), confirmed(event, peer)
    actor, method, body = leader, "post", command()
    kwargs = {"makerspace_id": space.pk, "pk": event.pk}
    if team:
        kwargs["team_id"] = team.pk
        team.seeking_members = True
        team.save(update_fields=["seeking_members"])
    route = "member-teams-" + operation
    if operation in ("create", "list"):
        route = "member-teams-list"
        kwargs.pop("team_id", None)
        method, body = ("post", command(0, name="A3 created team")) if operation == "create" else ("get", {})
    elif operation == "detail":
        method, body = "get", {}
    elif operation == "edit":
        route, method, body = "member-teams-detail", "patch", command(name="A3 renamed team", skills=["pcb"])
    elif operation in ("handover", "remove-member", "leave"):
        peer_row = model("HackathonTeamMember").objects.create(event=event, team=team, member=peer,
            application=peer_app, creator=leader, state="active")
        route = "member-team-" + operation if operation != "leave" else route
        body.update({"new_leader_id": peer.pk} if operation == "handover" else
                    {"member_id": peer.pk} if operation == "remove-member" else {})
    elif operation == "cancel":
        route, body = "member-team-cancel", command(reason_code="team_disbanded")
    elif operation in ("accept", "decline-request"):
        peer_row = model("HackathonTeamMember").objects.create(event=event, team=team, member=peer,
            application=peer_app, creator=peer, state="requested")
        body["request_id"] = peer_row.pk
        if operation == "decline-request":
            route = "member-team-decline-request"
    elif operation == "join-request":
        actor = peer
    elif operation.startswith("comments"):
        route = "member-team-comments"
        if operation == "comments-get":
            comment = model("TeamComment").objects.create(team=team, author=leader, encrypted_body="A3 retained note")
            method, body = "get", {}
        else:
            body["body"] = "A3 retained note"
    elif operation.startswith("finder"):
        kwargs.pop("team_id")
        route = "member-team-finder" if operation == "finder" else "member-team-finder-me"
        if operation == "finder-me-patch":
            method, body = "patch", command(0, opted_in=True, intro="A3 PCB maker", skills=["pcb"])
        else:
            method, body = "get", {}
            if operation == "finder-me-get":
                profile = model("HackathonFinderProfile").objects.create(event=event, member=leader,
                    opted_in=True, intro="A3 PCB maker", skills=["pcb"])
    client = member_client(actor, native)

    def inspect(response):
        if team:
            team.refresh_from_db()
        if operation == "create":
            saved = model("HackathonTeam").objects.get(pk=response.data["id"], event=event)
            assert (saved.name, saved.leader_id, saved.version) == ("A3 created team", actor.pk, 2)
            assert list(saved.memberships.values_list("member_id", "state", "application_id")) == [(actor.pk, "active", leader_app.pk)]
            assert audit(rows, "event.hackathon.team_created", saved, actor).count() == 1
        elif operation in ("list", "finder", "comments-get"):
            wanted = comment.pk if operation == "comments-get" else team.pk
            assert (response.data["count"], [r["id"] for r in response.data["results"]]) == (1, [wanted])
            if operation == "comments-get":
                assert response.data["results"][0]["body"] == "A3 retained note"
        elif operation.startswith("finder-me"):
            saved = model("HackathonFinderProfile").objects.get(event=event, member=leader)
            assert (response.data["id"], response.data["opted_in"], saved.intro, saved.skills) == (
                saved.pk, True, "A3 PCB maker", ["pcb"])
            if method == "patch":
                assert audit(rows, "event.hackathon.finder_updated", saved, actor).count() == 1
        elif operation == "detail":
            assert (response.data["id"], response.data["leader_member_id"], response.data["name"]) == (team.pk, leader.pk, team.name)
            assert [m["member_id"] for m in response.data["members"]] == [leader.pk]
        else:
            assert team.version == 2
            action = {"edit": "team_updated", "invite": "team_invite_created", "join-request": "team_join_requested",
                "accept": "team_member_joined", "decline-request": "team_join_declined", "leave": "team_member_left",
                "lock": "team_locked", "cancel": "team_disbanded", "handover": "team_leadership_transferred",
                "remove-member": "team_member_removed", "comments-post": "team_comment_added"}[operation]
            logs = audit(rows, "event.hackathon." + action, actor=actor) if operation != "lock" else (
                apps.get_model("audit", "AuditLog").objects.filter(
                    makerspace=space, action="event.hackathon.team_locked", target_id=str(team.pk), actor=None))
            assert logs.count() == 1
            if operation == "edit":
                assert (team.name, team.skills) == ("A3 renamed team", ["pcb"])
            elif operation in ("accept", "decline-request", "remove-member"):
                peer_row.refresh_from_db()
                assert peer_row.state == {"accept": "active", "decline-request": "declined", "remove-member": "removed"}[operation]
            elif operation == "join-request":
                assert list(team.memberships.filter(member=peer).values_list("state", flat=True)) == ["requested"]
            elif operation == "invite":
                saved = model("HackathonTeamInvite").objects.get(pk=response.data["id"], team=team)
                from apps.events.hackathons.team_invitations import digest
                assert saved.token_digest == digest(response.data["token"], purpose="token")
                assert (saved.created_by_id, saved.redeemed_at) == (actor.pk, None)
            elif operation == "comments-post":
                saved = model("TeamComment").objects.get(pk=response.data["id"], team=team)
                assert (saved.author_id, saved.encrypted_body) == (actor.pk, "A3 retained note")
            elif operation == "handover":
                assert team.leader_id == peer.pk
            elif operation == "lock":
                assert (team.state, len(team.roster_hash)) == ("locked", 64)
            elif operation in ("leave", "cancel"):
                assert list(team.memberships.filter(member=leader).values_list("state", flat=True)) == ["left"]
                assert team.state == ("disbanded" if operation == "cancel" else "forming")
        if method != "get":
            assert model("EventCommandReceipt").objects.filter(event=event, actor=actor,
                operation_uuid=body["operation_id"]).count() == 1

    gates = [("events", (404, "not_found")), ("events.hackathons", (404, "not_found")),
             ("membership", (403, "membership_required"))]
    if operation in ("handover", "remove-member"):
        gates.append(("events.team_moderation", (404, "not_found")))
    lost_authority = operation in ("leave", "cancel", "handover")
    def restored(response):
        # 590: cancel/leave replay their receipt after losing team standing.
        # Handover still requires leadership; no receipt grants a new command.
        team.refresh_from_db()
        if operation in ("leave", "cancel"):
            assert response_pair(response) == (200, None)
            assert response.data == {"id": team.pk, "event_id": event.pk, "version": 2,
                                     "state": "disbanded" if operation == "cancel" else "forming", "allowed_actions": []}
        if operation == "cancel":
            assert (team.state, list(team.memberships.values_list("state", flat=True))) == ("disbanded", ["left"])
        else:
            view = send(member_client(peer, native), "member-teams-detail",
                {"makerspace_id": space.pk, "pk": event.pk, "team_id": team.pk}, method="get")
            assert response_pair(view) == (200, None)
            assert (view.data["id"], view.data["leader_member_id"]) == (team.pk, peer.pk)
            assert [m["member_id"] for m in view.data["members"]] == ([leader.pk, peer.pk] if operation == "handover" else [peer.pk])
    cycle(space, client, route, kwargs, body, inspect, gates=gates, method=method,
        status=201 if operation in ("create", "comments-post") else 200,
        foreign=member_foreign(native), outsider=member_no_standing(space),
        restored=restored if lost_authority else None,
        restored_pair=(403, "leader_required") if operation == "handover" else (200, None) if lost_authority else None)

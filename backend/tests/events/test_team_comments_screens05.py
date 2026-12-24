"""screens-05 F6/F7: a team message names its author, and posting neither needs nor raises the team version."""
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from apps.events.hackathons import team_coordination


def test_each_message_carries_its_author_and_the_profile_is_read_once(monkeypatch):
    reads = []
    monkeypatch.setattr(team_coordination, "profile", lambda event_id, member_id: reads.append((event_id, member_id))
                        or {"display_name": f"Maker {member_id}"})
    team = SimpleNamespace(event_id=5, version=3)
    rows = [SimpleNamespace(pk=pk, team_id=9, team=team, author_id=author, encrypted_body="hi", created_at=None)
            for pk, author in ((1, 21), (2, 22), (3, 22))]
    project = team_coordination.comment_projector(SimpleNamespace(pk=21))
    shown = [project(row) for row in rows]
    assert [(row["member_id"], row["is_mine"], row["profile"]["display_name"]) for row in shown] == [
        (21, True, "Maker 21"), (22, False, "Maker 22"), (22, False, "Maker 22")]
    assert reads == [(5, 21), (5, 22)]


def test_a_message_posts_from_a_stale_team_version_and_leaves_the_version_alone(monkeypatch):
    finished, created = [], []
    team = SimpleNamespace(pk=9, state="forming", version=6)

    @contextmanager
    def command(**kwargs):
        yield SimpleNamespace(reference=None, finish=lambda *args, **kw: finished.append(args))

    def create(**kwargs):
        created.append(kwargs)
        return SimpleNamespace(pk=31)
    monkeypatch.setattr(team_coordination, "command", command)
    monkeypatch.setattr(team_coordination, "require_own_team", lambda **kwargs: team)
    monkeypatch.setattr(team_coordination, "record", lambda *args, **kwargs: None)
    monkeypatch.setattr(team_coordination, "TeamComment", SimpleNamespace(objects=SimpleNamespace(create=create)))
    row = team_coordination.comment(event_id=5, team_id=9, actor=SimpleNamespace(pk=21),
                                    data={"expected_version": 5, "body": "On my way"})
    assert (row.pk, team.version, created[0]["encrypted_body"], finished) == (31, 6, "On my way", [("team_comment", 31)])


@pytest.mark.django_db
def test_two_teammates_post_from_the_same_loaded_page():
    from tests.events.checkin_helpers import make_member
    from tests.events.programme.mentoring.helpers import led_team
    from tests.events.route_helpers_cx11a_a3 import command, model, prepare_admission, send, staff_world
    from tests.events.test_team_routes_cx11a_a3 import confirmed
    from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client

    space, _, _, rows = staff_world(False)
    prepare_admission(rows)
    event = rows["event"]
    leader, peer = make_member(space, username="s05-leader"), make_member(space, username="s05-peer")
    team = led_team(event, leader, "Night owls")
    confirmed(event, leader)
    model("HackathonTeamMember").objects.create(event=event, team=team, member=peer, application=confirmed(event, peer),
                                                creator=leader, state="active")
    kwargs = {"makerspace_id": space.pk, "pk": event.pk, "team_id": team.pk}
    for member in (leader, peer):
        posted = send(member_client(member, False), "member-team-comments", kwargs, {**command(), "body": "Hello"}, method="post")
        assert (posted.status_code, posted.data["member_id"], posted.data["is_mine"]) == (201, member.pk, True)
    listed = send(member_client(peer, False), "member-team-comments", kwargs, method="get")
    assert [(row["member_id"], row["is_mine"]) for row in listed.data["results"]] == [(leader.pk, False), (peer.pk, True)]

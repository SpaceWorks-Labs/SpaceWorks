"""Decision 296 review: only the team leader withdraws the team's submission, and never over a disqualification."""
from contextlib import contextmanager
from uuid import uuid4

import pytest
from django.db import transaction

from apps.core.lock_order import lock_domain_parent
from apps.events.models import Event
from apps.events.services_capabilities import admit_capabilities
from apps.events.submissions.errors import SubmissionError
from apps.events.submissions.models_projects import HackathonSubmission
from apps.events.submissions.pii import prepare_documents
from apps.events.submissions.ports import SubmissionContext
from apps.events.submissions.workflow import command
from tests.events.ticketing_helpers import account
from tests.submit_content_local.stage_helpers import run, save, world

pytestmark = pytest.mark.django_db


@pytest.fixture
def w(monkeypatch):
    row = world(monkeypatch, teams=1)
    row.member = account(f"teammate-{uuid4().hex[:8]}")
    boundary, leader = row.boundary, row.teams[0].user
    members = (leader.pk, row.member.pk)

    @contextmanager
    def locked(*, actor, event_id, team_id, action):
        def revalidate(event):
            assert (event.pk, team_id) == (row.event.pk, row.teams[0].team.pk)
            assert actor.pk in members

        # Each command starts a fresh strict scope, so the fixture boundary admits it there.
        admit_capabilities(row.event, "submissions.boundary_runtime.locked", actor=actor, revalidate=revalidate)
        with prepare_documents(event_id), transaction.atomic():
            rows = lock_domain_parent((row.event.makerspace_id,), Event.objects.all(), role="lock_only", strength="update")
            event = rows.get(pk=event_id)
            yield SubmissionContext(event=event, team_id=team_id, member_ids=members,
                                    leader_id=leader.pk, deadline=event.ends_at, late_policy="reject")
    boundary.locked = locked
    return row


def withdraw_as(w, actor, version):
    return command(actor=actor, event_id=w.event.pk, team_id=w.teams[0].team.pk, action="withdraw",
                   expected_version=version, data=None, operation_id=str(uuid4()))


def refused(call):
    with pytest.raises(SubmissionError) as caught:
        call()
    return caught.value.status_code, caught.value.detail["code"]


def test_a_team_member_who_is_not_the_leader_cannot_withdraw(w):
    version = save(w)["version"]
    assert refused(lambda: withdraw_as(w, w.member, version)) == (403, "leader_required")
    project = HackathonSubmission.objects.get(team=w.teams[0].team)
    assert (project.state, project.version) == ("draft", version)


def test_the_leader_withdraws(w):
    version = save(w)["version"]
    assert run(w, "withdraw", version)["state"] == "withdrawn"
    project = HackathonSubmission.objects.get(team=w.teams[0].team)
    assert (project.state, project.version) == ("withdrawn", version + 1)


def test_a_disqualified_project_cannot_be_withdrawn_over_the_decision(w):
    saved = save(w)
    projects = HackathonSubmission.objects.filter(pk=saved["id"])
    assert projects.update(state="disqualified") == 1
    assert refused(lambda: run(w, "withdraw", saved["version"])) == (409, "invalid_transition")
    project = projects.get()
    assert (project.state, project.version) == ("disqualified", saved["version"])

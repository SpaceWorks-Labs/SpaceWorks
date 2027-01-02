"""Decision 2223 (B04-r2 F4): the team and help screens ask the same number of queries for 2 and for 10 rows."""
from uuid import uuid4

import pytest
from django.apps import apps
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.events.hackathons import admission_stage_assign, admission_stage_review
from apps.events.hackathons.admission_stage_models import AdmissionStage
from apps.events.mentoring import projections, round_board
from apps.events.mentoring.help_facts import HelpFacts
from apps.events.mentoring.models_queue import EventHelpRequest, EventHelpType
from apps.events.mentoring.models_rounds import MentorRound
from apps.events.models import EventRegistration
from tests.events.programme.mentoring.helpers import led_team, setup_help
from tests.events.ticketing_helpers import account

pytestmark = pytest.mark.django_db


def _teams(event, adapter, count):
    for _ in range(count):
        leader = account(f"team-{uuid4().hex[:10]}")
        team = led_team(event, leader, f"Team-{uuid4().hex[:8]}")
        adapter.members[team.pk] = [leader.pk]


def _count(run):
    with CaptureQueriesContext(connection) as queries:
        run()
    return len(queries)


def test_round_board_queries_do_not_grow_with_teams(settings):
    space, event, _users, mentors, _roles, _team, adapter = setup_help(settings)
    round_ = MentorRound.objects.create(event=event, makerspace=space, index=1, key="progress", label="Progress",
                                        opens_at=event.starts_at, closes_at=event.ends_at)

    def board():
        return round_board.project(actor=mentors[0], event=event, round=round_)

    _teams(event, adapter, 1)
    two = _count(board)
    _teams(event, adapter, 8)
    assert len(board()["teams"]) == 10 and _count(board) == two


def test_help_queue_rows_cost_the_organiser_no_queries(settings):
    space, event, users, _mentors, _roles, team, adapter = setup_help(settings)
    kind = EventHelpType.objects.get(event=event)

    def raise_help(count):
        for _ in range(count):
            EventHelpRequest.objects.create(event=event, makerspace=space, team=team, type=kind, raised_by=users[0],
                                            exclusive_until=event.starts_at)

    def queue():
        rows = EventHelpRequest.objects.filter(event=event).select_related("type", "raised_by")
        facts = HelpFacts(actor=adapter.issuer, event=event, team_ids={team.pk})
        return [projections.help_request(row, actor=adapter.issuer, event=event, facts=facts) for row in rows]

    raise_help(2)
    two = _count(queue)
    raise_help(8)
    assert _count(queue) == two


def test_stage_progress_coverage_queries_do_not_grow_with_applications(settings):
    _space, event, _users, _mentors, _roles, _team, _adapter = setup_help(settings)
    stage = AdmissionStage.objects.create(event=event, position=1, name="Review", state="open")
    application_model = apps.get_model("events", "HackathonApplication")

    def apply(count):
        for _ in range(count):
            person = account(f"app-{uuid4().hex[:10]}")
            place = EventRegistration.objects.create(event=event, member=person, name=person.display_name,
                                                     email=person.email, status="registered",
                                                     registration_audience="accounts")
            application_model.objects.create(event=event, member=person, registration=place, state="submitted")

    def progress():
        rows = admission_stage_assign.candidates(stage)
        return admission_stage_review.coverage_counts(stage, rows, [])

    apply(2)
    two = _count(progress)
    apply(8)
    assert _count(progress) == two

"""Companion rows that a DEFERRED database invariant requires in the same transaction.

A deferred constraint trigger states "row X is only valid together with row Y".
Inserting X alone is not a fixture for X: it is rejected at commit (and by the
factory's immediate re-check). Each recipe below is read from the trigger body,
creates only the rows that trigger names, and runs full model validation, normal
save and every BEFORE trigger on them. No trigger is disabled or bypassed.
"""
from django.apps import apps
from django.utils import timezone

from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter

# label -> the deferred trigger whose condition the recipe satisfies (drift pin).
COMPANION_TRIGGERS = {
    # apps/events/migrations/0044_events_programme_guards.py:1375-1388: a team that is
    # not disbanded needs its leader as an ACTIVE member; a member row needs the
    # member's own application for the same event (team_member_guard, :1367).
    "events.HackathonTeam": "events_programme_team_leader_guard",
}


def _saved(row):
    from tests.census.adapters.d07_validation import validate_fixture
    validate_fixture(row)
    row.save()
    return row


def hackathon_team(team, world):
    if team.state == "disbanded":
        return
    application_model = apps.get_model("events.HackathonApplication")
    member_model = apps.get_model("events.HackathonTeamMember")
    application = application_model._base_manager.filter(event_id=team.event_id, member_id=team.leader_id).first()
    if application is None:
        application = _saved(application_model(event_id=team.event_id, member_id=team.leader_id))
    leader = _saved(member_model(event_id=team.event_id, team=team, application=application,
                                 member_id=team.leader_id, creator_id=team.leader_id,
                                 state="active", joined_at=timezone.now()))
    world.objects.setdefault(application_model._meta.label, application)
    world.objects.setdefault(member_model._meta.label, leader)


RECIPES = {"events.HackathonTeam": hackathon_team}


def closes_cycle(model, field):
    """A nullable FK whose target cannot exist without a row of `model`.

    HackathonSubmission.current_snapshot -> SubmissionSnapshot.submission (NOT
    NULL) -> HackathonSubmission: the submission is saved first, its snapshot is
    created for it, and only then does the submission point at that snapshot.
    """
    from django.db import models

    if not (isinstance(field, models.ForeignKey) and field.null) or field.has_default():
        return False
    target = field.remote_field.model
    return target is not model and any(
        isinstance(back, models.ForeignKey) and not back.null and back.remote_field.model is model
        for back in target._meta.concrete_fields)


def close_cycles(row, fields, world, lineage):
    """Create each cycle target for the saved row, link it, and re-validate fully."""
    if not fields:
        return
    from tests.census.adapters.d07_models import local_row
    world.objects[row._meta.label] = row  # The target's back-reference resolves to this row.
    for field in fields:
        setattr(row, field.name, local_row(field.remote_field.model, world, lineage))
    _saved(row)


def companions(row, world):
    recipe = RECIPES.get(row._meta.label)
    if recipe is None:
        return
    try:
        recipe(row, world)
    except UnsupportedAdapter:
        raise
    except Exception as exc:
        raise UnsupportedAdapter(f"{row._meta.label}: companion rejected: {type(exc).__name__}: {exc}") from exc

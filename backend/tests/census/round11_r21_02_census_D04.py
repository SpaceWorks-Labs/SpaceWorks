"""Round 21 shard 02 (decisions 627, 760): mentoring help-queue guards on the r17 programme world (``round11_r17_world.help_world``), New York space.

* ``help_workflow._detail_access``  a mentor reads a claimed request only while ``claim_expires_at > now`` (STRICT); at the instant the lease is lost
* ``help_workflow.comment.mutate``  a team comment is refused with ``help_expired`` once ``min(event end, expires_at) <= now`` (the deadline instant is already late)
* ``help_workflow._team``           the team-eligibility check is asked about the exact clock (``at = now``, no stale or UTC-day instant)
"""
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r17_world_census_D04 import claimed_request, help_request, help_world, probes, retire
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import key
from tests.census.round11_r17_world_census_D04 import DAY

_H = "events.mentoring.help_workflow"


def _on_shift(w):
    from apps.events.contributions.models_roles import EventRoleAssignment
    from apps.events.mentoring.models import MentorProfile
    window = [{"starts_at": (w.end - 30 * DAY).isoformat(), "ends_at": (w.end + 30 * DAY).isoformat()}]
    EventRoleAssignment.objects.filter(pk__in=[r.pk for r in w.roles]).update(availability=window)
    MentorProfile.objects.filter(event=w.event).update(availability=window)


def detail_access(invoke, case, patch):
    from apps.events.contributions.errors import ProgrammeError
    w = help_world(case, patch)
    _on_shift(w)
    for at, lost in zip(probes(case)[1], (False, True, True), strict=True):
        row = claimed_request(w, w.end)
        freeze(patch, at)
        try:
            invoke(w.mentors[0], w.event, row)
            refused = False
        except ProgrammeError as error:
            assert error.detail["code"] == "lease_lost", (case.name, at, error.detail)
            refused = True
        assert refused is lost, (case.name, at)
        retire(row.pk)


def comment_mutate(case, patch):
    from apps.events.contributions.errors import ProgrammeError
    from apps.events.mentoring import help_workflow
    from apps.events.mentoring.models import EventHelpComment
    w = help_world(case, patch)
    for at, expired in zip(probes(case)[1], (False, True, True), strict=True):
        row = help_request(w, team=w.team, origin="team", expires_at=w.end)
        freeze(patch, at)
        payload = {"operation_id": uuid4(), "expected_version": row.version, "body": "Census comment"}
        try:
            help_workflow.comment(actor=w.users[0], event_id=w.event.pk, help_id=row.pk, payload=payload, member_surface=True)
            refused = False
        except ProgrammeError as error:
            assert error.detail["code"] == "help_expired", (case.name, at, error.detail)
            refused = True
        assert refused is expired, (case.name, at)
        assert EventHelpComment.objects.filter(request=row).exists() is (not expired), (case.name, at)
        retire(row.pk)


def team_clock(invoke, case, patch):
    w = help_world(case, patch)
    asked = []
    teams = w.adapter.teams
    original = teams.require_eligible
    patch.setattr(teams, "require_eligible", lambda **values: (asked.append(values["at"]), original(**values))[1], raising=False)
    for at in probes(case)[1]:
        freeze(patch, at)
        invoke(w.users[0], w.event, w.team.pk)
        assert asked[-1] == at, (case.name, at, asked[-1])


CASES = {
    key("events.mentoring.help_workflow", "_detail_access"): callable_case(key(_H, "_detail_access"), detail_access),
    key(_H, "comment.mutate"): comment_mutate,
    key(_H, "_team"): callable_case(key(_H, "_team"), team_clock),
}
DATABASE_CASES = set(CASES)

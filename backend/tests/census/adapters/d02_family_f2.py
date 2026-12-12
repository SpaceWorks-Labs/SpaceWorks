"""D02 round 10 family F (2/2): contributor roles, deposits, people's choice, prizes, moderation, mentoring, org leave.

Same contract as ``d02_family_f``. Rows the product has no member-reachable writer for follow the pattern of the product's
own tests (an ORM insert inside ``boundary_tenant_write``); every state change that HAS a writer goes through it.
"""
from datetime import timedelta
from uuid import uuid4

from django.utils import timezone

from tests.census.adapters.d02_family_f import ADMIN, _event, credential_keys
from tests.census.adapters.d02_workflow_worlds import envelope

ROLE = ADMIN + "roles/<int:assignment_id>/"
RECONFIRM, ADMIT = ROLE + "reconfirm/", ROLE + "admit/"
SETTLE = ADMIN + "deposits/settle/"
CHOICE = ADMIN + "peoples-choice/publish/"
SPLIT = ADMIN + "prize-awards/<int:award_id>/split/"
FORFEIT = ADMIN + "prize-awards/<int:award_id>/forfeit/"
REINSTATE = ADMIN + "submissions/<int:submission_id>/reinstate/"
HELP = ADMIN + "help/"
NOMINATE = ADMIN + "mentor-rounds/<int:round_id>/nominations/"
LEAVE = "/api/v1/member/organizations/<int:pk>/leave/"
FILES = "/api/v1/member/makerspaces/<int:makerspace_id>/events/<int:pk>/stage-forms/<int:stage_form_id>/files/"


def _features(world, *keys):
    space = world.space
    space.enabled_features = sorted(set(space.enabled_features) | set(keys))
    space.save(update_fields=["enabled_features"])


def _submitted(world, role):
    """draft -> applied through the owner's own edit/submit, as the contribution world does for approve/reject."""
    from apps.events.contributions import role_workflow as roles
    from tests.census.adapters.d02_contribution_world import role_payload
    event = _event(world)
    role.refresh_from_db()
    if role.state == "draft":
        roles.edit(actor=role.member, event_id=event.pk, assignment_id=role.pk,
                   payload=role_payload(event, role.version), submit=True)
        role.refresh_from_db()
    return role


# ---- contributor roles ----------------------------------------------------------------------------
def reconfirm_world(world, operation, actor):
    """Only an imported role is reconfirmed; the product's own tests mark one with a plain field save."""
    if operation.path != RECONFIRM:
        return
    role = _submitted(world, world.objects["role"])
    role.imported_inert = True
    role.save(update_fields=["imported_inert"])


def admit_world(world, operation, actor):
    """An approved contributor who is NOT the participant actor (admission creates that person's registration)."""
    if operation.path != ADMIT or "d02f_ticket" in world.objects:
        return
    from apps.events.contributions import role_workflow as roles
    from apps.events.models import EventTicketType
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d02_contribution_world import role_payload
    from tests.events.checkin_helpers import make_member
    credential_keys()
    _features(world, "events.ticket_types")
    event, person = _event(world), make_member(world.space, "d02-contributor-admit")
    role = roles.apply(actor=person, event_id=event.pk, posting_id=world.objects["posting"].pk,
                       payload=role_payload(event)).row
    role = _submitted(world, role)
    roles.transition(actor=actor, event_id=event.pk, assignment_id=role.pk, payload=envelope(role.version), action="approve")
    role.refresh_from_db()
    with boundary_tenant_write(world.space.pk):
        ticket = EventTicketType.objects.create(event=event, makerspace=world.space, name="D02 contributor seat",
                                                purpose="contributor", amount=0, capacity=2)
    world.objects.update(role=role, assignment=role, d02f_ticket=ticket)


def _admit_values(world, operation, serializer, bindings):
    world.objects["role"].refresh_from_db()
    return {"ticket_type_id": world.objects["d02f_ticket"].pk, "capacity_policy": "event_capacity",
            "expected_version": world.objects["role"].version}


# ---- money and prizes -----------------------------------------------------------------------------
def deposits_world(world, operation, actor):
    """A refundable deposit configured through the options writer, on an event that has already ended."""
    from apps.events.judging import options
    from apps.events.judging.models_options import HackathonProgrammeOptions
    from apps.events.models import Event
    _features(world, "events.deposits", "charges.enabled", "charges.events")
    event = _event(world)
    row = HackathonProgrammeOptions.objects.filter(event=event).first()
    if not (row and row.deposit_amount):
        options.update(event.pk, actor=actor, data=envelope(row.version if row else 0, deposit_amount="500.00"))
    past = timezone.now() - timedelta(days=2)
    Event.objects.filter(pk=event.pk).update(starts_at=past, ends_at=past + timedelta(hours=8))


def _settle_values(world, operation, serializer, bindings):
    from apps.events.judging.models_options import HackathonProgrammeOptions
    return {"expected_version": HackathonProgrammeOptions.objects.get(event=_event(world)).version}


def choice_world(world, operation, actor):
    """People's choice switched on with voting already closed, through its own settings writer."""
    from apps.events.judging import peoples_choice
    from apps.events.judging.models_peoples_choice import PeoplesChoiceConfig
    event, now = _event(world), timezone.now()
    if not PeoplesChoiceConfig.objects.filter(event=event).exists():
        peoples_choice.update(event.pk, actor=actor, data=envelope(
            0, enabled=True, opens_at=(now - timedelta(hours=2)).isoformat(), closes_at=(now - timedelta(hours=1)).isoformat()))


def _choice_values(world, operation, serializer, bindings):
    from apps.events.judging.models_peoples_choice import PeoplesChoiceConfig
    return {"expected_version": PeoplesChoiceConfig.objects.get(event=_event(world)).version}


def _split_values(world, operation, serializer, bindings):
    from tests.census.adapters.d02_family_a3 import _prize_split
    return _prize_split(world, operation, serializer, bindings)


def forfeit_world(world, operation, actor):
    """HOOKS_FIRST. A finalized result whose announcement is old enough that the claim window has closed.

    ResultAnnouncement is append-only and one-per-result, so the default 'published now' world cannot be aged; as in
    tests/events/prize_world_cx11a_a2.py the announcement is inserted with its past publication time instead."""
    from apps.events.judging import options
    from apps.events.judging.models_options import HackathonProgrammeOptions
    from apps.events.judging.models_results import ResultAnnouncement, ResultPublicationState
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d02_judging_world import judging
    if "judging_round" not in world.objects:
        judging(world, finalized=True, published=False)
    event = _event(world)
    if not ResultAnnouncement.objects.filter(event=event).exists():
        with boundary_tenant_write(world.space.pk):
            announcement = ResultAnnouncement.objects.create(
                event=event, result=world.objects["result"], published_by=actor,
                published_at=timezone.now() - timedelta(days=3))
            ResultPublicationState.objects.create(event=event, current_announcement=announcement)
    row = HackathonProgrammeOptions.objects.filter(event=event).first()
    if not (row and row.prize_claim_days):
        options.update(event.pk, actor=actor, data=envelope(row.version if row else 0, prize_claim_days=1))


# ---- submissions, mentoring, organisations --------------------------------------------------------
def reinstate_world(world, operation, actor):
    """Reinstate undoes a disqualification: staff triage the (already eligible) project as ineligible first."""
    from apps.events.submissions.moderation import triage
    project = world.objects["submission"]
    project.refresh_from_db()
    if project.triage != "ineligible":
        triage(actor=actor, event_id=_event(world).pk, submission_id=project.pk, operation_id=str(uuid4()),
               expected_version=project.version, triage="ineligible", reason="D02 reviewed disqualification")
        project.refresh_from_db()


def help_world(world, operation, actor):
    """A mentor may raise help only for a team an ACTIVE mentor assignment gives them."""
    if operation.path != HELP or operation.method != "POST":
        return
    from apps.events.mentoring import assignment_workflow
    from apps.events.mentoring.models_queue import MentorTeamAssignment
    event, team = _event(world), _peer_team(world)
    if not MentorTeamAssignment.objects.filter(event=event, team_id=team.pk).exists():
        assignment_workflow.assign(actor=actor, event_id=event.pk, proposed=False,
                                   payload=envelope(event.version, team_ids=[team.pk], mode="round_robin"))


def nominate_world(world, operation, actor):
    """A nomination follows a completed (not away) visit: claim the team, then submit the visit."""
    from apps.events.mentoring import round_workflow
    from apps.events.mentoring.models_rounds import MentorRoundCheckin
    event, team, round_ = _event(world), _peer_team(world), world.objects["round"]
    round_.refresh_from_db()
    if MentorRoundCheckin.objects.filter(round=round_, team_id=team.pk).exists():
        return
    lease = round_workflow.visit(actor=actor, event_id=event.pk, round_id=round_.pk, team_id=team.pk,
                                 payload=envelope(round_.version), action="claim").row
    round_workflow.visit(actor=actor, event_id=event.pk, round_id=round_.pk, team_id=team.pk, action="submit",
                         payload=envelope(lease.version, lease_uuid=lease.lease_uuid, generation=lease.generation,
                                          answers={}, away=False))


def leave_world(world, operation, actor):
    """The actor holds a non-governing membership of an organisation that keeps a governor after they leave."""
    if "d02f_org" in world.objects:
        return
    from apps.accounts.models import User
    from apps.organizations import governance
    from apps.organizations.models import Organization, OrganizationMembership
    org = Organization.objects.create(name="D02 leave org", slug="d02-leave-org")
    OrganizationMembership.objects.create(organization=org, user=actor, governance_actions=[])
    governor = User.objects.create_user(username="d02-org-governor", access_status="active")
    OrganizationMembership.objects.create(organization=org, user=governor,
                                          governance_actions=sorted(governance.GOVERNANCE_ACTIONS))
    # "organization" is the key the keyed-receipt oracle binds OrganizationLeaveReceipt.organization to (d02_keyed.py).
    world.objects.update(d02f_org=org, organization=org)


def _leave_values(world, operation, serializer, bindings):
    from apps.organizations.member_leave import membership_version
    from apps.organizations.models import OrganizationMembership
    row = OrganizationMembership.objects.get(organization=world.objects["d02f_org"], user=world.actor)
    return {"expected_version": membership_version(row)}


def _file_values(world, operation, serializer, bindings):
    """A stage upload names a FILE question of the pinned revision and the response's current version."""
    if operation.path != FILES:
        return {}
    response = world.objects["response"]
    response.refresh_from_db()
    return {"question_id": "attachment", "expected_response_version": response.version, "size_bytes": 128,
            "mime": "application/pdf", "filename": "d02-attachment.pdf"}


HOOKS = {RECONFIRM: reconfirm_world, ADMIT: admit_world, SETTLE: deposits_world, CHOICE: choice_world,
         FORFEIT: forfeit_world, REINSTATE: reinstate_world, HELP: help_world, NOMINATE: nominate_world,
         LEAVE: leave_world}
HOOKS_FIRST = {FORFEIT}
VALUES = {ADMIT: _admit_values, SETTLE: _settle_values, CHOICE: _choice_values, SPLIT: _split_values,
          LEAVE: _leave_values, FILES: _file_values}


def _mentor_team_values(world, operation, serializer, bindings):
    """Raising help for, or nominating, the team the hooks gave this mentor (an active assignment / a completed visit)."""
    values = {"team_id": _peer_team(world).pk}
    if operation.path == NOMINATE:
        round_ = world.objects["round"]
        round_.refresh_from_db()
        values["expected_version"] = round_.version
    return values


VALUES.update({HELP: _mentor_team_values, NOMINATE: _mentor_team_values})


def _peer_team(world):
    """A team the mentor is NOT on: a mentor can neither visit nor be assigned their own team (policy.visit_eligible,
    round_workflow.visit 'mentor_conflict'), and the shared programme team is the actor's own."""
    if "d02f_peer_team" not in world.objects:
        from apps.events.hackathons import team_workflow
        from tests.census.adapters.d02_team_world import _confirmed_peer
        peer = _confirmed_peer(world, "mentored")
        world.objects["d02f_peer_team"] = team_workflow.create(event_id=_event(world).pk, actor=peer,
                                                               data=envelope(name="D02 mentored team"))
    return world.objects["d02f_peer_team"]

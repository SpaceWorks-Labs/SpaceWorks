"""D07-INV lane D shard, part 4 (CEN-CD): staged forms, supervised machine sessions, member event history, platform bodies.

Loaded by `inv_lanes_D07` (import touches no database). State comes from the writers production uses:

* staged forms: D02's `staged()` world (`flow.configure` -> `flow.transition` -> `flow.request_activation` -> the bounded
  `reconcile_event` worker) already builds the stage form, assignment and response; the shared probe left their ids unbound and every
  command body at a version the sampler invented (`stale_version`). `stage_form_bindings` binds the ids, `stage_form_facts` writes the
  CURRENT versions, read from the rows after the family seed ran (the factory seeds the family first, then asks FACTS).
* supervised sessions: the rows `tests/machines/test_supervised_routes_cx11b_g2.py` builds (an open session, a participant with a
  presence visit, a use), with the feature switched on for the space.
* member event history: the actor needs a community-track membership (as lane B's committed world gives its manager).
* platform bodies: `limits-bulk` names real spaces and one real quota key; the telemetry PATCH sends the service's own defaults.
"""
from datetime import timedelta
from uuid import uuid4

STAGE_FORM_ROUTES = frozenset({"admin-event-stage-form-detail", "admin-event-stage-form-publish", "admin-event-stage-form-retire",
                               "admin-event-stage-form-activate"})
ASSIGNMENT_ROUTES = frozenset({"admin-event-stage-assignment-cancel", "admin-event-stage-assignment-reassign",
                               "admin-event-stage-assignment-extend", "admin-event-stage-assignment-reopen"})
RESPONSE_ROUTES = frozenset({"admin-event-stage-response-detail", "admin-event-stage-response-finance-detail"})
SUPERVISED_FEATURE = "machines.supervised_sessions"
EXTRA_PLATFORM_OPERATIONS = frozenset({"admin-platform-space-limits-bulk", "admin-platform-telemetry"})  # read by test_inv_platform_D07


def _admitted(world):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    return boundary_tenant_write(world.space.pk)


# ---- staged forms ---------------------------------------------------------------------------------------------------------------
def _stage_rows(world):
    """Fresh copies of the family seed's rows (versions move with every command), or None when the family was not seeded."""
    row = world.objects.get("stage_form")
    if row is None:
        return None
    from apps.events.models import Event
    from apps.events.staged_forms.definition_models import EventStageForm
    from apps.events.staged_forms.response_models import StageFormResponse
    form = EventStageForm.objects.get(pk=row.pk)
    assignment = world.objects.get("stage_assignment")
    assignment = form.assignments.filter(pk=assignment.pk).first() if assignment is not None else None
    response = StageFormResponse.objects.filter(pk=world.objects["response"].pk).first() if "response" in world.objects else None
    return form, assignment, response, Event.objects.get(pk=form.event_id)


def stage_form_bindings(operation, world):
    name = operation.bare_name
    if name not in STAGE_FORM_ROUTES | ASSIGNMENT_ROUTES | RESPONSE_ROUTES:
        return {}
    rows = _stage_rows(world)
    if rows is None:
        return {}
    form, assignment, response, _event = rows
    if name in STAGE_FORM_ROUTES:
        return {"stage_form_id": form.pk}
    if name in ASSIGNMENT_ROUTES and assignment is not None:
        return {"assignment_id": assignment.pk}
    if name in RESPONSE_ROUTES and response is not None:
        return {"response_id": response.pk}
    return {}


def stage_form_facts(operation, world):
    from django.utils import timezone
    name = operation.bare_name
    if name not in STAGE_FORM_ROUTES | ASSIGNMENT_ROUTES | {"admin-event-stage-form-list", "admin-event-stage-shortlist"}:
        return {}
    rows = _stage_rows(world)
    if rows is None:
        return {}
    form, assignment, response, event = rows
    base = {"operation_id": str(uuid4())}
    due = (timezone.now() + timedelta(days=2)).isoformat()
    if name == "admin-event-stage-form-list":  # a NEW form (a second slug), as `staged()` configures the first
        return {**base, "expected_version": 0, "settings": {
            "slug": "d07-second-form", "title": "D07 second form", "stage": "application", "due_after_seconds": 86400,
            "lock_on_next_stage": False, "reminder_offsets": []}}
    if name in STAGE_FORM_ROUTES:
        found = {**base, "expected_version": form.version}
        if name == "admin-event-stage-form-activate":
            found.update(preview=True, confirmed=False, due_at=due, participant_ids=[world.actor.pk])
        return found
    if name == "admin-event-stage-shortlist":
        return {**base, "expected_version": event.version, "participant_ids": [world.actor.pk], "published": False,
                "reason_code": "d07_census"}
    found = {**base, "expected_version": assignment.version if assignment is not None else 1,
             "expected_response_version": response.version if response is not None else None,
             "expected_stage_form_version": form.version, "reason_code": "d07_census", "reason": "d07 census", "confirmed": True}
    if name != "admin-event-stage-assignment-cancel":
        found["due_at"] = due
    if name == "admin-event-stage-assignment-reassign":
        found["replacement_form_revision_id"] = form.current_revision_id
    return found


# ---- supervised machine sessions ------------------------------------------------------------------------------------------------
def supervised(operation, world):
    name = operation.bare_name
    if not name.startswith("member-supervised"):
        return {}
    from django.utils import timezone
    from apps.machines.models import Machine, SupervisedParticipant, SupervisedSession, SupervisedUse
    from apps.presence.models import PresenceSession
    from tests.census.adapters.d07_models import local_row
    from tests.rbac_f6_helpers import community_member
    machine = local_row(Machine, world)
    now = timezone.now()
    with _admitted(world):
        space = world.space
        if SUPERVISED_FEATURE not in (space.enabled_features or []):
            space.enabled_features = sorted({*(space.enabled_features or []), SUPERVISED_FEATURE})
            space.save(update_fields=["enabled_features"])
        student = community_member(space, "d07-student").user
        if not PresenceSession.objects.filter(makerspace=space, account=student).exists():
            PresenceSession.objects.create(makerspace=space, account=student, member=student, status="visiting", started_at=now,
                                           expires_at=now + timedelta(hours=2))
        if name == "member-supervised-session-open":
            SupervisedSession.objects.filter(machine=machine, closed_at__isnull=True).update(closed_at=now)
            return {"machine_id": machine.pk}
        session = SupervisedSession.objects.filter(makerspace=space, machine=machine, closed_at__isnull=True).first()
        if session is None:
            session = SupervisedSession.objects.create(makerspace=space, machine=machine, instructor=world.actor,
                                                       opened_at=now - timedelta(minutes=10), note="d07")
        if name == "member-supervised-sessions":
            return {}
        if name in {"member-supervised-session", "member-supervised-supervisees", "member-supervised-people"}:
            return {"pk": session.pk}
        if not SupervisedParticipant.objects.filter(session=session, user=student).exists():
            SupervisedParticipant.objects.create(session=session, user=student, added_by=world.actor, added_at=now - timedelta(minutes=5))
        if name in {"member-supervised-use-start", "member-supervised-supervisee-remove", "member-supervised-session-close"}:
            found = {"pk": session.pk}
            if name == "member-supervised-supervisee-remove":
                found["user_id"] = student.pk
            if name != "member-supervised-use-start" and not SupervisedUse.objects.filter(session=session, user=student).exists():
                SupervisedUse.objects.create(session=session, user=student, instructor=world.actor,
                                             started_at=now - timedelta(minutes=2), note="d07")
            return found
        use = SupervisedUse.objects.filter(session=session, user=student, ended_at__isnull=True).first() or SupervisedUse.objects.create(
            session=session, user=student, instructor=world.actor, started_at=now - timedelta(minutes=2), note="d07")
        return {"pk": use.pk}


def supervised_facts(operation, world):
    name = operation.bare_name
    if name == "member-supervised-session-open":
        return {"note": "d07 workshop"}
    if name in {"member-supervised-supervisees", "member-supervised-use-start"}:
        from tests.rbac_f6_helpers import community_member
        with _admitted(world):
            student = community_member(world.space, "d07-student").user
        return {"user_id": student.pk, **({"note": "d07 cut"} if name == "member-supervised-use-start" else {})}
    return {}


# ---- public machine rows --------------------------------------------------------------------------------------------------------
PUBLIC_MACHINE_ROUTES = frozenset({"public-machines-now", "public-machine-details", "public-machine-detail"})


def public_machines(operation, world):
    """The space's local Machine listed publicly (`is_public` and `is_active`: the two columns `machines_now` and the detail
    catalogue filter on), with the public-detail feature on for the detail routes."""
    if operation.bare_name not in PUBLIC_MACHINE_ROUTES:
        return {}
    from apps.machines.models import Machine
    from tests.census.adapters.d07_models import local_row
    machine = local_row(Machine, world)
    with _admitted(world):
        Machine.objects.filter(pk=machine.pk).update(is_public=True, is_active=True)
        space = world.space
        if "machines.public_detail" not in (space.enabled_features or []):
            space.enabled_features = sorted({*(space.enabled_features or []), "machines.public_detail"})
            space.save(update_fields=["enabled_features"])
    return {"pk": machine.pk} if operation.bare_name == "public-machine-detail" else {}


# ---- member event history + platform bodies -------------------------------------------------------------------------------------
def event_history(operation, world):
    """The actor is also a community member of the space (the staff row alone is not a member surface)."""
    if operation.bare_name != "member-event-history":
        return {}
    from apps.makerspaces.models import MakerspaceMembership
    with _admitted(world):
        if not MakerspaceMembership.objects.filter(makerspace=world.space, user=world.actor, assigned_role__slug="member").exists():
            MakerspaceMembership.objects.create(user=world.actor, makerspace=world.space, role=MakerspaceMembership.Role.CUSTOM,
                                                status="active", assigned_role=world.space.roles.get(slug="member"))
    return {}


def platform_bodies(operation, world):
    if operation.bare_name == "admin-platform-space-limits-bulk":
        return {"makerspace_ids": [world.space.pk], "set": {"events_monthly": 100}}
    if operation.bare_name == "admin-platform-telemetry" and operation.method == "PATCH":
        from apps.analytics.telemetry_service import defaults
        return {"config": defaults()}
    return {}


BUILDERS = (stage_form_bindings, supervised, public_machines, event_history)
FACTS = (stage_form_facts, supervised_facts, platform_bodies)

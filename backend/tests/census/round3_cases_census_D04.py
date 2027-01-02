"""Independent time contracts for internal services without request serializers."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.scenarios_census_D04 import EDGE, key


def date_context(invoke, case, patch):
    """Event dates belong to the event zone, independently of the space zone."""
    schema = {"questions": [], "form_id": "census-stage", "revision": 1}
    event = SimpleNamespace(pk=7, event_date_revision=3, timezone_name="America/New_York",
                            makerspace=SimpleNamespace(timezone="Asia/Tokyo"))
    response = SimpleNamespace(event=event, form_revision=SimpleNamespace(schema=schema))
    start, end = case.bounds
    for at, day in ((start - EDGE, case.date - timedelta(days=1)), (start, case.date),
                    (end - EDGE, case.date), (end, case.date + timedelta(days=1))):
        event.starts_at = at
        assert invoke(response=response) == {**schema, "event_context": {
            "event_id": 7, "event_date_revision": 3, "timezone_name": "America/New_York",
            "as_of_date": day.isoformat()}}
        assert schema == {"questions": [], "form_id": "census-stage", "revision": 1}


def system_admission(event, actor):
    """The same live admission the reconcile task enters before it locks deadlines.

    Events-private rows (stage responses) refuse access without a matching live grant, so the
    census enters ``staged_forms.tasks.reconcile_event`` exactly as production does - a fresh strict
    scope plus the shared ``admit_capabilities`` - never a patched or bypassed gate.
    """
    from contextlib import ExitStack

    from apps.encryption.events_admission import grant_scope, strict_scope
    from apps.events.services_capabilities import admit_capabilities

    stack = ExitStack()
    stack.enter_context(strict_scope(fresh=True))
    stack.enter_context(grant_scope())
    try:
        admit_capabilities(event, "staged_forms.tasks.reconcile_event", context={"actor": actor})
    except BaseException:
        stack.close()
        raise
    return stack


def event_world(case):
    from apps.events.models import Event
    from tests.census.adapters.d04_world import seed_world

    world = seed_world(case.now)
    start, end = case.bounds
    event = Event.objects.create(makerspace=world.space, title="Census time",
        status="published", starts_at=start, ends_at=end, timezone_name="America/New_York",
        registration_audience="accounts")
    return world, event


def deadline_lock(invoke, case, patch):
    from django.db import transaction
    from apps.audit.models import AuditLog
    from apps.events.programme.form_models import EventFormRevision
    from apps.events.staged_forms.definition_models import EventStageForm
    from apps.events.staged_forms.response_models import StageFormAssignment, StageFormResponse

    world, event = event_world(case)
    start, end = case.bounds
    for initial in ("draft", "submitted", "locked", "withdrawn"):
        form = EventStageForm.objects.create(event=event, slug=initial, title=initial,
            stage="application", due_after_seconds=86400)
        revision = EventFormRevision.objects.create(event=event, form_key="stage", selector_kind="stage",
            selector_id=form.pk, revision=1, schema={"schema_version": 2, "form_id": str(form.form_id),
                "revision": 1, "questions": []})
        assignment = StageFormAssignment.objects.create(stage_form=form, event=event, owner_member=world.actor,
            creation_operation_id=uuid4(), trigger_key="census", trigger_revision=1, pinned_form_revision=revision,
            triggered_at=start, opens_at=start, base_due_at=end, effective_due_at=end)
        existing = start if initial in ("locked", "withdrawn") else None
        response = StageFormResponse.objects.create(assignment=assignment, event=event, owner_member=world.actor,
            form_revision=revision, state=initial, version=4, locked_at=existing, answer_locked_at=existing)
        logs = AuditLog.objects.filter(makerspace=world.space, target_id=str(response.pk),
                                       action="event.stage_form.response_locked")
        assert logs.count() == 0
        with system_admission(event, world.actor), transaction.atomic():
            response = StageFormResponse.objects.select_for_update().get(pk=response.pk)
            assert invoke(response=response, now=end) is None
            response.refresh_from_db()
            changed = initial in ("draft", "submitted")
            expected = ("locked", 5, end, end) if changed else (initial, 4, existing, existing)
            assert (response.state, response.version, response.locked_at, response.answer_locked_at) == expected
            assert logs.count() == int(changed)
            if changed:
                assert logs.get().meta == {"response_id": response.pk, "new_state": "locked"}
            assert invoke(response=response, now=end + EDGE) is None
            response.refresh_from_db()
            assert (response.state, response.version, response.locked_at, response.answer_locked_at) == expected
            assert logs.count() == int(changed)


def deposit_summary(invoke, case, patch):
    from apps.audit.models import AuditLog
    from apps.events.judging import deposits
    from apps.events.judging.models_options import HackathonProgrammeOptions

    world, event = event_world(case)
    end = case.bounds[1]
    options = HackathonProgrammeOptions.objects.create(event=event, deposit_amount=Decimal("10"),
        deposit_requires_submission=True, deposits_settled_at=None)
    before = AuditLog.objects.filter(makerspace=world.space).count()
    for at, ended in ((end - EDGE, False), (end, True), (end + EDGE, True)):
        patch.setattr(deposits.timezone, "now", lambda: at)
        assert invoke(event=event, actor=world.actor) == {
            "event_id": event.pk, "amount": Decimal("10"), "requires_submission": True,
            "settled_at": None, "event_ended": ended, "rows": [], "retry_count": 0}
        options.refresh_from_db()
        assert (options.version, options.deposits_settled_at) == (1, None)
        assert AuditLog.objects.filter(makerspace=world.space).count() == before


CASES = {
    key("events.staged_forms.response_workflow", "schema_context"): callable_case(
        key("events.staged_forms.response_workflow", "schema_context"), date_context),
    key("events.staged_forms.response_workflow", "lock_at_deadline_locked"): callable_case(
        key("events.staged_forms.response_workflow", "lock_at_deadline_locked"), deadline_lock),
    key("events.judging.deposits", "summary"): callable_case(
        key("events.judging.deposits", "summary"), deposit_summary),
}
DATABASE_CASES = {key("events.staged_forms.response_workflow", "lock_at_deadline_locked"),
                  key("events.judging.deposits", "summary")}

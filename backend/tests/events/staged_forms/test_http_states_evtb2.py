"""EVT-GAP-B2 states cells for the organiser stage-form routes (decisions 1123, 1150, 1172): the definition commands (list
POST create, detail PATCH, publish, retire, activate preview), the assignment commands (cancel, extend, reopen, reassign) and
the shortlist, each driven over HTTP on a PUBLISHED, a COMPLETED and a CANCELLED event.

Contract (stage_workflow, assignment_workflow, milestone_workflow): none of these commands reads `Event.status`; they read the
definition or assignment version, the staff permission and the idempotency key. So a cancelled and a completed event take the
same exact command as a published one and write the same audited state. (The OWNER's draft/save/submit routes are different:
a cancelled event refuses them, see test_http_states_evtgd.py.)
"""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.audit.services import record
from apps.events.models import Event
from apps.events.programme.form_models import EventFormRevision
from apps.events.staged_forms.definition_models import EventStageForm
from apps.events.staged_forms.milestone_models import EventStageMilestone
from apps.events.staged_forms.response_models import StageFormAssignment, StageFormResponse
from apps.events.staged_forms.stage_workflow import activate_locked
from apps.events.staged_forms.trigger_service import Participant
from .conftest import definition, participant
from .test_inline_submission import outer

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]
STATES = ["published", "completed", "cancelled"]
QUESTIONS = [{"id": "answer", "type": "short_text", "label": "Answer", "required": True}]


def _send(env, name, kwargs, body, method="post"):
    client = APIClient()
    client.force_authenticate(env.manager)
    key = str(uuid4())
    body = {"operation_id": key, **body}
    return getattr(client, method)(reverse(name, kwargs={"pk": env.event.pk, **kwargs}), body, format="json",
                                   HTTP_IDEMPOTENCY_KEY=key)


def _audits(env, action):
    return AuditLog.objects.filter(makerspace=env.space, action=action).count()


@pytest.mark.parametrize("status", STATES)
def test_stage_form_definition_commands_apply_in_every_event_state(stage_env, status):
    env = stage_env
    Event.objects.filter(pk=env.event.pk).update(status=status)
    created = _send(env, "admin-event-stage-form-list", {}, {"expected_version": 0, "settings": {
        "slug": "evtb2", "title": "Checklist", "stage": "application", "opening_mode": "trigger",
        "due_mode": "after_trigger", "due_after_seconds": 86400}})
    assert created.status_code == 201, created.data
    row = EventStageForm.objects.get(event=env.event, slug="evtb2")
    assert row.state == "draft"
    schema = {"schema_version": 2, "form_id": str(row.form_id), "revision": 1, "questions": QUESTIONS}
    patched = _send(env, "admin-event-stage-form-detail", {"stage_form_id": row.pk},
                    {"expected_version": row.version, "settings": {"title": "Checklist v2"}, "schema": schema}, "patch")
    assert patched.status_code == 200, patched.data
    row.refresh_from_db()
    assert row.title == "Checklist v2" and row.current_revision_id is not None
    published = _send(env, "admin-event-stage-form-publish", {"stage_form_id": row.pk}, {"expected_version": row.version})
    assert published.status_code == 200, published.data
    row.refresh_from_db()
    assert row.state == "published" and row.published_at is not None
    previewed = _send(env, "admin-event-stage-form-activate", {"stage_form_id": row.pk}, {
        "expected_version": row.version, "preview": True, "confirmed": False,
        "due_at": (env.now + timedelta(days=3)).isoformat(), "participant_ids": [env.owner.pk]})
    assert previewed.status_code == 200, previewed.data
    assert not StageFormAssignment.objects.filter(stage_form=row).exists()
    retired = _send(env, "admin-event-stage-form-retire", {"stage_form_id": row.pk}, {"expected_version": row.version})
    assert retired.status_code == 200, retired.data
    row.refresh_from_db()
    assert row.state == "retired" and row.retired_at is not None
    assert [_audits(env, a) for a in ("event.stage_form.configured", "event.stage_form.published", "event.stage_form.retired")] == [2, 1, 1]


@pytest.mark.parametrize("status", STATES)
def test_stage_assignment_commands_apply_in_every_event_state(stage_env, status):
    env = stage_env
    registration, application = participant(env)
    row = definition(env, questions=QUESTIONS)
    with outer(env) as (event, locks):
        assignment = activate_locked(definition=row, subject=Participant(event, env.owner.pk, registration, application),
                                     locks=locks)
    Event.objects.filter(pk=env.event.pk).update(status=status)

    def command(extra):
        a = StageFormAssignment.objects.get(pk=assignment.pk)
        r = StageFormResponse.objects.filter(assignment=a).first()
        return {"expected_version": a.version, "expected_response_version": r.version if r else None,
                "expected_stage_form_version": EventStageForm.objects.get(pk=row.pk).version,
                "reason_code": "no_longer_required", "reason": "Staff decision", "confirmed": True, **extra}

    def send(action, extra=None):
        return _send(env, f"admin-event-stage-assignment-{action}", {"assignment_id": assignment.pk}, command(extra or {}))

    due = (env.now + timedelta(days=4)).isoformat()
    extended = send("extend", {"due_at": due})
    assert extended.status_code == 200, extended.data
    reopened = send("reopen", {"due_at": (env.now + timedelta(days=5)).isoformat()})
    assert reopened.status_code == 200, reopened.data
    cancelled = send("cancel")
    assert cancelled.status_code == 200, cancelled.data
    assert StageFormAssignment.objects.get(pk=assignment.pk).state == "cancelled"
    revision = EventFormRevision.objects.create(event=env.event, form_key="stage", selector_kind="stage", selector_id=row.pk,
        revision=2, schema={**row.current_revision.schema, "revision": 2})
    AuditLog.objects.create(makerspace=env.space, action="event.stage_form.published", target_type="events.eventstageform",
                            target_id=str(row.pk), meta={"stage_form_id": row.pk, "revision_id": revision.pk}) \
        if False else None
    from apps.audit.services import record as audit_record
    audit_record(env.manager, "event.stage_form.published", makerspace=env.space, target=row,
                 meta={"stage_form_id": row.pk, "revision_id": revision.pk})
    reassigned = send("reassign", {"replacement_form_revision_id": revision.pk,
                                   "due_at": (env.now + timedelta(days=6)).isoformat()})
    assert reassigned.status_code == 200, reassigned.data
    final = StageFormAssignment.objects.get(pk=assignment.pk)
    assert final.state != "cancelled" and final.pinned_form_revision_id == revision.pk
    assert Event.objects.get(pk=env.event.pk).status == status


@pytest.mark.parametrize("status", STATES)
def test_stage_shortlist_publishes_and_withdraws_in_every_event_state(stage_env, status):
    env = stage_env
    participant(env)
    Event.objects.filter(pk=env.event.pk).update(status=status)
    body = {"participant_ids": [env.owner.pk], "reason_code": "meets_criteria"}
    published = _send(env, "admin-event-stage-shortlist", {}, {**body, "published": True,
                                                              "expected_version": Event.objects.get(pk=env.event.pk).version})
    assert published.status_code == 200, published.data
    marker = EventStageMilestone.objects.get(event=env.event, member_id=env.owner.pk)
    assert marker.withdrawn_at is None
    withdrawn = _send(env, "admin-event-stage-shortlist", {}, {**body, "published": False,
                                                              "expected_version": Event.objects.get(pk=env.event.pk).version})
    assert withdrawn.status_code == 200, withdrawn.data
    marker.refresh_from_db()
    assert marker.withdrawn_at is not None
    assert [_audits(env, a) for a in ("event.stage_form.shortlist_published", "event.stage_form.shortlist_withdrawn")] == [1, 1]

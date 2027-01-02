"""B03 r2 F5: the stage console's screens are tested against what these serializers really send.

No database: the lowest permission and lookup helpers are stubbed; the projection and serializer code is real.
Run with WRITE_CONTRACT=1 to refresh the stored sample the frontend tests import.
"""
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

from rest_framework.renderers import JSONRenderer

from apps.events import event_authority
from apps.events.models import Event
from apps.events.programme.form_models import EventFormRevision
from apps.events.staged_forms import activation_runs, console, serializers
from apps.events.staged_forms.definition_models import EventStageForm

SAMPLE = (Path(__file__).resolve().parents[3]
          / "frontend/src/features/staff/eventStageForms/stageConsole.contract.json")
AT = datetime(2030, 1, 1, 9, tzinfo=timezone.utc)
SCHEMA = {"schema_version": 2, "form_id": "00000000-0000-0000-0000-000000000001", "revision": 2,
          "questions": [{"id": "answer", "type": "short_text", "label": "Answer", "required": True}]}
PUBLISHED = [{"id": 31, "revision": 2, "published_at": AT}]
MANAGER = SimpleNamespace(pk=1)


def stub_authority(monkeypatch, *, edit=True, full=True):
    monkeypatch.setattr(event_authority, "can", lambda actor, event, permission, **_more: edit)
    monkeypatch.setattr(event_authority, "can_manage_grants", lambda actor, event: full)
    monkeypatch.setattr(console, "published_revisions", lambda space, ids: {pk: list(PUBLISHED) for pk in ids})
    monkeypatch.setattr(activation_runs, "recent_runs", lambda definition, actor: [])


def definition(**values):
    revision = EventFormRevision(id=31, revision=2, schema=SCHEMA)
    fields = dict(id=6, event=Event(id=41, makerspace_id=2), slug="travel", title="Travel form", stage="pre_event",
                  state="published", version=3, form_id=UUID(SCHEMA["form_id"]), current_revision=revision,
                  due_mode="event_start", due_event_offset_seconds=-86400, opening_mode="trigger",
                  audience={"roles": [], "track_ids": [], "travel_requested": None})
    return EventStageForm(**{**fields, **values})


def assignment_row():
    stage_form = SimpleNamespace(
        title="Travel form", version=3, stage="pre_event", activation_point="", required=True, missed_action="warn",
        blocked_actions=[], lock_on_next_stage=False, audience={}, opening_mode="trigger", opens_at=None,
        opening_offset_seconds=None, due_mode="event_start", due_at=None, due_after_seconds=None,
        due_event_offset_seconds=-86400, reminder_offsets=[], published_at=AT)
    submitted = SimpleNamespace(all=lambda: [SimpleNamespace(revision=1)])
    return SimpleNamespace(
        pk=17, event_id=41, stage_form_id=6, stage_form=stage_form, policy_snapshot={}, version=4, state="completed",
        effective_due_at=AT, opens_at=AT, due_revision=1, pinned_form_revision_id=31,
        pinned_form_revision=SimpleNamespace(schema=SCHEMA), owner_member_id=11,
        owner_member=SimpleNamespace(display_name="Asha Rao", username="asha"),
        response=SimpleNamespace(pk=44, version=2, submitted_revisions=submitted), submitted_revision_number=1)


def sample():
    projector = console.assignment_projector(MANAGER, SimpleNamespace(makerspace_id=2), manager=True,
                                             organizer=True, finance=False)
    listed = console.authoring_actions(MANAGER, SimpleNamespace())
    value = {
        "list": {"count": 1, "next": None, "previous": None, "allowed_actions": listed,
                 "results": [serializers.StageDefinitionSerializer(definition()).data]},
        "detail": serializers.StageDefinitionDetailSerializer(definition(), context={"actor": MANAGER}).data,
        "assignments": {"count": 1, "next": None, "previous": None, "results": [projector(assignment_row())]},
    }
    return json.loads(JSONRenderer().render(value))


def test_the_stored_sample_is_what_the_server_sends(monkeypatch):
    stub_authority(monkeypatch)
    value = sample()
    if os.environ.get("WRITE_CONTRACT"):
        SAMPLE.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    assert value == json.loads(SAMPLE.read_text(encoding="utf-8"))
    row = value["assignments"]["results"][0]
    assert set(row) <= set(serializers.StageAssignmentSerializer().fields)
    assert set(row["allowed_actions"]) == {"cancel", "extend", "reopen", "reassign"}


def test_actions_follow_the_rules_the_commands_enforce(monkeypatch):
    stub_authority(monkeypatch)
    published = console.definition_actions(MANAGER, definition())
    assert {"stage_edit", "stage_publish", "stage_retire", "stage_activate", "stage_blocking_policy"} == set(published)
    draft = console.definition_actions(MANAGER, definition(state="draft"))
    assert "stage_activate" not in draft and "stage_retire" not in draft and "stage_publish" in draft
    assert console.definition_actions(MANAGER, definition(state="retired")) == ["stage_blocking_policy"]

    stub_authority(monkeypatch, full=False)
    assert console.definition_actions(MANAGER, definition(missed_action="block")) == []
    assert "stage_blocking_policy" not in console.authoring_actions(MANAGER, SimpleNamespace())
    row = assignment_row()
    row.stage_form.missed_action = "block"
    projector = console.assignment_projector(MANAGER, SimpleNamespace(makerspace_id=2), manager=True,
                                             organizer=False, finance=False)
    result = projector(row)
    assert result["allowed_actions"] == [] and result["organizer_detail_available"] is False
    assert result["submitted_revisions"] == []

    stub_authority(monkeypatch, edit=False)
    assert console.definition_actions(MANAGER, definition()) == []
    assert console.authoring_actions(MANAGER, SimpleNamespace()) == []

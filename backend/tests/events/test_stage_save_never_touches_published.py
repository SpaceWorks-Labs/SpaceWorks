"""B03 r4 F1: saving a published stage form never writes its published columns. Database-free:
the real `configure` and `transition` run, with the lock, the queries and the writes replaced."""
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from apps.events import event_authority
from apps.events.programme.form_models import EventFormRevision
from apps.events.staged_forms import stage_workflow
from apps.events.staged_forms.definition_models import EventStageForm
from apps.events.staged_forms.publication import has_unpublished_changes
from apps.forms_schema.schema_v2 import validate_schema
from apps.payments.event_payouts.errors import PayoutError


@pytest.fixture
def form(monkeypatch):
    row = EventStageForm(pk=5, event_id=1, title="Published", required=False, state="published", version=1,
                         due_after_seconds=100, audience={"roles": []}, missed_action="none")
    row.current_revision = EventFormRevision(pk=9, revision=1, schema={})
    stored = []

    def save(self, *args, **kwargs):
        stored.append((self.title, self.required, self.due_after_seconds, self.audience, self.missed_action))

    @contextmanager
    def command(**kwargs):
        event = SimpleNamespace(pk=1, version=1, save=lambda **k: None)

        def cas(target):
            stage_workflow.require(kwargs["data"]["expected_version"] == target.version, "stale_version")

        yield SimpleNamespace(replay=None, event=event, actor=None, audit=lambda *a, **k: None, cas=cas,
                              finish=lambda value, **k: value)

    manager = SimpleNamespace(select_for_update=lambda: SimpleNamespace(get=lambda **kwargs: row))
    monkeypatch.setattr(EventStageForm, "save", save)
    monkeypatch.setattr(EventStageForm, "objects", manager)
    monkeypatch.setattr(stage_workflow, "command", command)
    monkeypatch.setattr(stage_workflow, "validate_definition", lambda *a: None)
    monkeypatch.setattr(stage_workflow, "require_stage_schema", lambda *a: None)
    monkeypatch.setattr(event_authority, "can_manage_grants", lambda *a: True)
    return row, stored


def save(row, version=None, **settings):
    stage_workflow.configure(event_id=1, actor=None, stage_form_id=row.pk,
                             data={"expected_version": version or row.version, "settings": settings})


PUBLISHED = ("Published", False, 100, {"roles": []}, "none")


def test_first_and_second_save_wait_and_publish_applies_them(form):
    row, stored = form
    save(row, title="First", required=True, due_after_seconds=60, audience={"roles": ["mentor"]},
         missed_action="block")
    save(row, title="Second")
    assert stored == [PUBLISHED, PUBLISHED]
    assert row.draft_settings == {"title": "Second", "required": True, "due_after_seconds": 60,
                                  "audience": {"roles": ["mentor"]}, "missed_action": "block"}
    stage_workflow.transition(event_id=1, actor=None, stage_form_id=row.pk, publish=True,
                              data={"expected_version": row.version})
    assert stored[-1] == ("Second", True, 60, {"roles": ["mentor"]}, "block")
    assert row.draft_settings is None and row.published_revision_number == 1


def test_saving_the_published_values_back_discards_the_draft(form):
    row, stored = form
    save(row, title="Changed")
    save(row, title="Published")
    assert stored == [PUBLISHED, PUBLISHED] and row.draft_settings is None


def test_a_save_that_lost_the_race_with_publish_is_refused(form):
    row, stored = form
    save(row, title="Mine")
    seen = row.version
    stage_workflow.transition(event_id=1, actor=None, stage_form_id=row.pk, publish=True,
                              data={"expected_version": seen})
    published = stored[-1]
    with pytest.raises(PayoutError):
        save(row, version=seen, title="Late")
    assert stored[-1] == published and row.title == "Mine"


def question(label):
    return {"schema_version": 2, "form_id": "3f0c8a52-7d0e-4c55-9a43-0d3a6f1b2c4d", "revision": 1,
            "questions": [{"id": "q1", "type": "short_text", "label": label, "required": False}]}


@pytest.fixture
def asked(form, monkeypatch):
    """B03 r5 F1: a published form with questions; appended revisions are kept here."""
    row, _ = form
    revisions = [EventFormRevision(pk=1, revision=1, schema=validate_schema(question("Name"), context="stage"))]

    def append(*, event, actor, target, schema):
        number = len(revisions) + 1
        canonical = {**validate_schema(schema, context="stage"), "revision": number}
        revisions.append(EventFormRevision(pk=number, revision=number, schema=canonical))
        return revisions[-1]

    monkeypatch.setattr(stage_workflow, "append_locked", append)
    monkeypatch.setattr(EventFormRevision, "objects", SimpleNamespace(
        get=lambda **kwargs: revisions[kwargs["revision"] - 1]))
    row.current_revision, row.published_revision_number = revisions[0], 1
    return row, revisions


def send(row, label):
    schema = {**question(label), "revision": row.current_revision.revision}
    stage_workflow.configure(event_id=1, actor=None, stage_form_id=row.pk,
                             data={"expected_version": row.version, "settings": {}, "schema": schema})


def test_saving_the_same_questions_adds_no_revision(asked):
    row, revisions = asked
    send(row, "Name")
    assert len(revisions) == 1 and not has_unpublished_changes(row)


def test_putting_the_published_questions_back_leaves_nothing_unpublished(asked):
    row, revisions = asked
    send(row, "Full name")
    assert has_unpublished_changes(row)
    send(row, "Name")
    assert len(revisions) == 3 and not has_unpublished_changes(row)


def test_a_retired_form_keeps_no_draft(asked):
    row, revisions = asked
    send(row, "Full name")
    save(row, title="Waiting")
    stage_workflow.transition(event_id=1, actor=None, stage_form_id=row.pk, publish=False,
                              data={"expected_version": row.version})
    assert row.draft_settings is None and row.current_revision is revisions[0]

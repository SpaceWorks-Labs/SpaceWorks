"""B03 r4 F1: saving a published stage form never writes its published columns. Database-free:
the real `configure` and `transition` run, with the lock, the queries and the writes replaced."""
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from apps.events import event_authority
from apps.events.programme.form_models import EventFormRevision
from apps.events.staged_forms import stage_workflow
from apps.events.staged_forms.definition_models import EventStageForm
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

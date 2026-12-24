"""B03 r3 F2: the editor's view and the published columns stay apart. Database-free."""
from apps.events.programme.form_models import EventFormRevision
from apps.events.staged_forms.definition_models import EventStageForm
from apps.events.staged_forms.publication import has_unpublished_changes, live_revision, staged


def test_staged_settings_do_not_touch_the_published_row():
    row = EventStageForm(pk=1, title="Published", state="published",
                         draft_settings={"title": "Draft", "due_at": "2026-12-01T10:00:00+00:00"})
    view = staged(row)
    assert (view.title, view.due_at.year, row.title, row.due_at) == ("Draft", 2026, "Published", None)
    assert has_unpublished_changes(row)


def test_the_live_revision_is_the_published_number(monkeypatch):
    published, draft = EventFormRevision(pk=1, revision=1), EventFormRevision(pk=2, revision=2)
    monkeypatch.setattr(EventFormRevision.objects, "get", lambda **kwargs: published if kwargs["revision"] == 1 else None)
    row = EventStageForm(pk=1, event_id=1, state="published", current_revision=draft, published_revision_number=1)
    assert live_revision(row) is published and has_unpublished_changes(row)
    row.published_revision_number = None
    assert live_revision(row) is draft and not has_unpublished_changes(row)

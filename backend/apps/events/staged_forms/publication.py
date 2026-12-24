"""What members and activation read, kept apart from what staff are still editing.

A published definition's columns are the published settings and `published_revision_number`
names the published questions. Later edits wait in `draft_settings` and `current_revision`
until staff publish again.
"""
from copy import copy

from apps.events.programme.form_models import EventFormRevision


def live_revision(definition):
    """The revision members and activation get; a never-published form has only its draft."""
    current, number = definition.current_revision, definition.published_revision_number
    if number is None or current is not None and current.revision == number:
        return current
    return EventFormRevision.objects.get(event_id=definition.event_id, form_key="stage",
        selector_kind="stage", selector_id=definition.pk, revision=number)


def staged(row):
    """A copy of the definition as the editor sees it: unpublished settings laid over the row."""
    if not row.draft_settings:
        return row
    view = copy(row)
    for name, value in row.draft_settings.items():
        setattr(view, name, None if value is None else row._meta.get_field(name).to_python(value))
    return view


def editor_view(row):
    """Where a save writes: the row itself while it is a draft, else a copy that is never saved."""
    view = staged(row)
    return copy(view) if view is row and row.state == "published" else view


def waiting_settings(row, view, saved):
    """The settings that differ from the published ones; saving a published value back drops it."""
    changed = {name: getattr(view, name) for name in {*(row.draft_settings or {}), *saved}
               if getattr(view, name) != getattr(row, name)}
    return {name: value.isoformat() if hasattr(value, "isoformat") else value
            for name, value in sorted(changed.items())} or None


def has_unpublished_changes(row):
    current = row.current_revision
    return row.state == "published" and (bool(row.draft_settings) or current is not None
        and row.published_revision_number not in (None, current.revision))

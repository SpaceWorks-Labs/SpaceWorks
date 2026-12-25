"""The round-trip tests can clear a source whose rows protect each other (B08-r3 F1). No database."""
import pytest
from django.apps import apps
from django.db.models import ProtectedError

from tests.tenant_migration.materialization_helpers import _delete_all

Project = apps.get_model("events", "HackathonSubmission")
Snapshot = apps.get_model("events", "SubmissionSnapshot")


class Table:
    """One row of a model, held as long as `held_by` says another row still points at it."""

    def __init__(self, model, held_by):
        self.model, self.held_by, self.rows, self.pointers = model, held_by, 1, 1

    def all(self):
        return self

    def filter(self, **_only_filled_ones):
        return self

    def update(self, **pointer):
        assert list(pointer.values()) == [None]
        emptied, self.pointers = self.pointers, 0
        return emptied

    def delete(self):
        if holders := self.held_by():
            raise ProtectedError("still named", holders)
        self.rows = 0


def _tables(monkeypatch, *, loop):
    projects = Table(Project, lambda: {Snapshot(pk=1)} if snapshots.rows else set())
    snapshots = Table(Snapshot, lambda: {Project(pk=1)} if projects.rows and projects.pointers else set())
    snapshots.pointers = 0  # a snapshot's own pointer to its project is never empty
    projects.pointers = int(loop)
    for table in (projects, snapshots):
        monkeypatch.setitem(table.model._meta.__dict__, "base_manager", table)
    return projects, snapshots


@pytest.mark.parametrize("loop", [True, False])
@pytest.mark.parametrize("first", [Project, Snapshot])
def test_a_project_and_its_newest_snapshot_are_both_cleared(monkeypatch, loop, first):
    projects, snapshots = _tables(monkeypatch, loop=loop)
    _delete_all(first)
    _delete_all(Project)
    assert (projects.rows, snapshots.rows) == (0, 0)


def test_a_project_that_only_seems_to_protect_itself_is_cleared(monkeypatch):
    """What Django really says: the snapshot would go by cascade, so the error names the project alone."""
    projects = Table(Project, lambda: {Project(pk=1)} if projects.pointers else set())
    monkeypatch.setitem(Project._meta.__dict__, "base_manager", projects)
    _delete_all(Project)
    assert projects.rows == 0


def test_a_loop_without_an_optional_pointer_is_reported(monkeypatch):
    projects, _snapshots = _tables(monkeypatch, loop=True)
    monkeypatch.setattr(projects, "update", lambda **_pointer: 0)
    with pytest.raises(ProtectedError):
        _delete_all(Project)

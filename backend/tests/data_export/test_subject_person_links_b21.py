"""backend-B21 F2, F7 and suspicion 5: a person's own export is complete, and holds nobody else."""

import re
from types import SimpleNamespace

import pytest
from django.apps import apps

from apps.data_export import subject_left_out as left_out
from apps.data_export.datasets import DATASET_SPECS, DATASETS
from apps.data_export.subject_archive import project_subject_row
from apps.data_export.subject_person_paths import OWN_ROWS, PATHS, REACHED_THROUGH
from apps.data_export.subject_private_columns import PRIVATE_COLUMNS
from apps.data_export.subject_runtime import RUNTIME_FIELDS
from apps.data_export.subject_selectors import SUBJECT_PATHS
from apps.data_export.types import Fidelity
from apps.maintenance.incidents.models import Incident
from apps.makerspaces.models_lost_found import LostFoundItem

ME, OTHER = 7, 8


def _dataset(label):
    return next(row for row in DATASETS.values() if row.model == label and row.fidelity is Fidelity.PORTABLE)


def _lands_on_a_person(label, path):
    model = apps.get_model(label)
    for step in path.split("__"):
        model = model._meta.get_field(step).related_model
    return model._meta.label == "accounts.User"


def test_every_model_with_a_person_in_it_is_exported_or_says_why_not():
    found = left_out.problems()
    assert not found, "\n".join(found)


def test_the_guard_notices_a_new_model_and_a_stale_reason(monkeypatch):
    links = left_out.person_links()
    monkeypatch.setattr(left_out, "person_links", lambda: {
        **{label: columns for label, columns in links.items() if label != "accounts.UserMFA"},
        "sample.NewDiary": {"writer"}, "sample.StaffLog": {"created_by"}})
    assert left_out.problems() == ["sample.NewDiary (writer): give it a path or a reason",
                                   "accounts.UserMFA: left out, but no person is in it"]


@pytest.mark.parametrize("label", sorted(PATHS))
def test_each_path_ends_at_the_person_and_has_a_dataset(label):
    assert label in DATASET_SPECS and SUBJECT_PATHS[label] == PATHS[label]
    assert all(_lands_on_a_person(label, path) for path in PATHS[label])


def test_own_rows_name_real_columns_and_are_in_no_other_part():
    for label, spec in OWN_ROWS.items():
        columns = {field.attname for field in apps.get_model(label)._meta.concrete_fields}
        assert set(spec.fields) <= columns, label
        assert not spec.makerspace or f"{spec.makerspace}_id" in columns, label
        assert all(_lands_on_a_person(label, path) for path in spec.paths), label
        assert label not in {*SUBJECT_PATHS, *RUNTIME_FIELDS, *REACHED_THROUGH}, label


def test_left_out_columns_exist_and_no_key_is_copied():
    looks_secret = re.compile(r"digest|secret|token|fingerprint|(object|staging|verification|dedup|idempotency)_key$|sha256")
    for label in {*PATHS, *REACHED_THROUGH, *PRIVATE_COLUMNS}:
        fields = {field.name for field in apps.get_model(label)._meta.concrete_fields}
        hidden = set(" ".join(PRIVATE_COLUMNS.get(label, {}).values()).split())
        copied = {column.sources[0] for column in _dataset(label).columns} - hidden
        assert not {name for name in copied if looks_secret.search(name)}, label
        assert hidden <= fields, (label, hidden - fields)
    for label, spec in OWN_ROWS.items():
        assert not {name for name in spec.fields if looks_secret.search(name)}, label


def test_the_file_says_what_it_leaves_out_and_why():
    report = left_out.left_out_report()
    assert all(row["why"] and row["kinds"] for row in report["records"])
    assert any("accounts.UserMFA" in row["kinds"] for row in report["records"])
    assert {"kind": "makerspaces.MembershipRecord", "fields": ["staff_notes"]}.items() <= next(
        row for row in report["fields"] if row["kind"] == "makerspaces.MembershipRecord").items()


def _incident(**people):
    row = Incident(pk=1, makerspace_id=4, kind="injury", title="Cut finger", description="Ben slipped",
                   location="Wood shop", involved_note="Ben Ode", resolution_note="Staff: careless", **people)
    return project_subject_row(_dataset("maintenance.Incident"), row, ME)


def test_a_sponsor_learns_only_that_something_happened():
    data = _incident(involved_user_id=OTHER, sponsor_user_id=ME)
    assert data["kind"] == "injury" and "occurred_at" in data
    assert not {"Cut finger", "Ben slipped", "Wood shop", "Ben Ode", "Staff: careless", OTHER} & set(data.values())


def test_the_person_involved_gets_the_report_without_the_staff_notes():
    data = _incident(involved_user_id=ME, sponsor_user_id=OTHER)
    assert data["description"] == "Ben slipped"
    assert not {"Ben Ode", "Staff: careless", OTHER} & set(data.values())


@pytest.mark.parametrize(("asked", "collected", "sees_note", "sees_name"), [
    (ME, OTHER, True, False), (OTHER, ME, False, True), (ME, ME, True, True)])
def test_a_lost_item_shows_each_person_only_their_own_part(asked, collected, sees_note, sees_name):
    row = LostFoundItem(pk=1, makerspace_id=4, description="Blue bag", details="Holds a passport",
                        claim_requested_by_id=asked, claim_note="Red tag inside", claimed_by_id=collected,
                        claimed_by_name="Collected by name", disposal_note="Binned")
    values = set(project_subject_row(_dataset("makerspaces.LostFoundItem"), row, ME).values())
    assert "Blue bag" in values and not {"Holds a passport", "Binned", OTHER} & values
    assert ("Red tag inside" in values) is sees_note
    assert ("Collected by name" in values) is sees_name


def test_a_removed_module_does_not_stop_the_export(monkeypatch):
    from apps.data_export import subject_person_paths as paths
    monkeypatch.setattr(paths, "OWN_ROWS", {"gone.Model": paths.OwnRows(("user",), ("id",))})
    monkeypatch.setattr("apps.accounts.staff_identity.actor_ids_for", lambda user: {ME})
    assert list(paths.own_rows(SimpleNamespace(pk=ME), 4)) == []

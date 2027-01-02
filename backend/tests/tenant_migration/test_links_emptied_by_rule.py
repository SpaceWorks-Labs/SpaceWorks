"""The check after an import knows which people are left unnamed by a rule (no database).

A device that somebody had revoked, or a waiver that somebody had witnessed, stopped the whole move: the import
emptied the link as it should, and the check then looked for the person.
"""
import pytest
from django.apps import apps

from apps.tenant_migration import verification
from apps.tenant_migration.insertion_errors import ImportVerificationError
from apps.tenant_migration.row_references import WAIVER_EVIDENCE, _clear_walk_in_waiver_evidence
from apps.tenant_migration.target_projection import TARGET_FIELD_PROJECTION
from tests.tenant_migration.test_soft_references import PkMap, _references

MEMBERSHIP = "makerspaces.MakerspaceMembership"


def _people(label):
    return [field for field in apps.get_model(label)._meta.local_concrete_fields
            if field.is_relation and field.related_model._meta.label == "accounts.User"]


def _emptied():
    """Every link to a person that the importer empties, from the importer's own rules."""
    by_rule = {(label, field.name) for label, name in TARGET_FIELD_PROJECTION for field in _people(label)
               if field.name == name and TARGET_FIELD_PROJECTION[label, name].resolved_value(label, name) is None}
    row = {field.column: 7 for field in apps.get_model(MEMBERSHIP)._meta.local_concrete_fields}
    _clear_walk_in_waiver_evidence(MEMBERSHIP, {}, row, None)
    return sorted(by_rule | {(MEMBERSHIP, field.name) for field in _people(MEMBERSHIP) if row[field.column] is None})


def _check(monkeypatch, label, wrong=(), empty=()):
    people = _people(label)
    source = {field.attname: "9" for field in people}
    actual = {field.attname: None if field.name in empty else 3 for field in people} | dict.fromkeys(wrong)
    monkeypatch.setattr(verification, "_reference_rows", lambda *_args: [(source, actual)])
    monkeypatch.setattr(verification, "_verify_semantic_row", lambda *_args: None)
    verification._verify_reference_remaps(None, [apps.get_model(label)], PkMap({("accounts.User", "9"): 3}), _references())


@pytest.mark.parametrize("label,name", _emptied())
def test_a_person_left_unnamed_by_a_rule_does_not_stop_the_move(monkeypatch, label, name):
    empty = [emptied for owner, emptied in _emptied() if owner == label]
    _check(monkeypatch, label, empty=empty)
    with pytest.raises(ImportVerificationError):  # and the rule is kept: nobody may be named there
        _check(monkeypatch, label, empty=[other for other in empty if other != name])


def test_the_two_links_that_stopped_a_move_are_among_them():
    assert {("devices.Device", "revoked_by"), (MEMBERSHIP, "witnessed_by")} <= set(_emptied())
    assert "witnessed_by" in WAIVER_EVIDENCE


def test_a_person_lost_without_a_rule_still_stops_the_move(monkeypatch):
    with pytest.raises(ImportVerificationError):
        _check(monkeypatch, "devices.Device", wrong=["created_by_id"], empty=["revoked_by"])

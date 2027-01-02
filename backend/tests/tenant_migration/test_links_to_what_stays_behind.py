"""A link to a record that stays behind on purpose never stops a move (no database).

An open application never travels, but the export used to send the rows around it. A link that may be empty is
emptied and counted in the report; a row that cannot stand without the record stays behind with it.
"""
from types import SimpleNamespace

import pytest
from django.apps import apps

from apps.data_export.models import EXPORTED_MODELS
from apps.tenant_migration import row_references, soft_references
from apps.tenant_migration.insertion_errors import PrimaryKeyMapUnavailable
from apps.tenant_migration.row_dispositions import ImportAccounting, preallocate_model
from apps.tenant_migration.target_projection import FK_POLICIES, ROW_POLICIES, RowDisposition
from apps.tenant_migration.target_projection_types import ReferenceDisposition
from tests.tenant_migration.test_soft_references import PkMap, _references

MEMBERSHIP = "makerspaces.MakerspaceMembership"
# Links with a rule of their own, which fills in something else or leaves the row out.
OWN_RULE = {edge for edge, policy in FK_POLICIES.items()
            if policy.disposition is not ReferenceDisposition.REMAP_RESOLVED}


def _links(null):
    """Every link of a travelling model to a kind that (sometimes) stays behind."""
    partly = {label for label, policy in ROW_POLICIES.items() if policy.disposition is RowDisposition.DROP}
    return sorted((label, field.name) for label in EXPORTED_MODELS
                  for field in apps.get_model(label)._meta.local_concrete_fields
                  if field.is_relation and bool(field.null) is null and field.related_model._meta.label in partly
                  and (label, field.name) not in OWN_RULE)


def _only(model, name):
    """The model as the importer sees it, with this one link."""
    meta = model._meta
    return SimpleNamespace(_meta=SimpleNamespace(
        label=meta.label, pk=meta.pk, local_concrete_fields=[meta.get_field(name)]))


@pytest.mark.parametrize("label,name", _links(null=True))
def test_an_optional_link_to_what_stays_behind_is_emptied_and_counted(monkeypatch, label, name):
    monkeypatch.setattr("apps.tenant_migration.portable_staff.apply_staff_role", lambda *_args: False)
    model, references = apps.get_model(label), _references()
    field, target = model._meta.get_field(name), model._meta.get_field(name).related_model._meta.label
    source, row = {"id": "5", field.attname: "70"}, {field.column: 70}
    assert row_references._remap_foreign_keys(_only(model, name), source, row, None, PkMap({}), None, references)
    assert row == {field.column: None}
    assert soft_references.report(references) == [{"record": label, "deleted_record": target, "count": 1}]
    held = _references([(target, 70)])  # there, and nobody left it out: a fault of the import
    with pytest.raises(PrimaryKeyMapUnavailable):
        row_references._remap_foreign_keys(_only(model, name), source, {field.column: 70}, None, PkMap({}), None, held)


@pytest.mark.parametrize("label,name", _links(null=False))
def test_a_row_that_needs_what_stays_behind_stays_behind_with_it(label, name):
    model = apps.get_model(label)
    field, target = model._meta.get_field(name), model._meta.get_field(name).related_model._meta.label
    row = {field.attname: "70"}
    references = _references()
    assert soft_references.needs_one_that_stays_behind(model, row, references)
    assert soft_references.report(references) == [{"record": label, "deleted_record": target, "count": 1}]
    assert not soft_references.needs_one_that_stays_behind(model, row, _references([(target, 70)]))


def test_the_grouping_choice_of_an_open_application_is_left_out_and_counted():
    label, accounting, references = "groupings.RequestGroupingValue", ImportAccounting(), _references()
    references.archive.rows = lambda _label: iter([{"id": "5", "makerspace_id": "1", "request_id": "70",
                                                    "dimension_id": "2", "value_id": "3"}])
    preallocate_model(apps.get_model(label), references.archive, None, references, None, accounting, None,
                      SimpleNamespace(add_row=lambda *_args: None, flush=lambda: None))
    assert (accounting.dropped, references.left_out) == ({label: 1}, {label: {"5"}})


def test_any_other_missing_record_still_stops_the_move():
    """A membership someone left out is checked before the import; a row that still needs it is not dropped."""
    product = apps.get_model("inventory.InventoryAsset")
    assert not soft_references.stays_behind("inventory.InventoryProduct", 70, _references())
    assert not soft_references.needs_one_that_stays_behind(product, {"product_id": "70"}, _references())
    references = _references()
    references.left_out[MEMBERSHIP] = {"70"}
    term = apps.get_model("makerspaces.MembershipTerm")
    assert not soft_references.needs_one_that_stays_behind(term, {"membership_id": "70"}, references)

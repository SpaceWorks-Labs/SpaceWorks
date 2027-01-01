"""Every account a carried row names has a mapping when the row is rewritten (no database).

Two lists must agree: `RequiredIdentitySet.add_row` collects the people an import resolves, and
`_remap_foreign_keys` looks each user column up. A field the first skips and the second reads ends
every real import with "No primary-key mapping exists for accounts.User".
"""

import pytest
from django.apps import apps

from apps.data_export.models import EXPORTED_MODELS
from apps.data_export.references import RAW_USER_REFERENCE_FIELDS
from apps.tenant_migration.identity_resolution import RequiredIdentitySet
from apps.tenant_migration.insertion_errors import PrimaryKeyMapUnavailable
from apps.tenant_migration.row_references import _remap_foreign_keys


class Collected(RequiredIdentitySet):
    def __init__(self):
        self.ids = set()

    def add(self, source_user_id, *, mandatory=True):
        self.ids.add(source_user_id)


class Mapping:
    def __init__(self, people):
        self.people = people

    def lookup(self, model, source_pk):
        if model._meta.label == "accounts.User" and source_pk not in self.people:
            raise PrimaryKeyMapUnavailable(f"No primary-key mapping exists for {model._meta.label}.")
        return source_pk


class References:
    member_role_pk = 1


def _row(model):
    fields = [field for field in model._meta.local_concrete_fields if field.is_relation]
    return {field.attname: number for number, field in enumerate(fields, start=101)}


def _remap(model, row, people):
    columns = {field.column: row.get(field.attname) for field in model._meta.local_concrete_fields}
    _remap_foreign_keys(model, {"id": 1, **row}, columns, None, Mapping(people), None, References())
    return columns


def test_every_account_column_of_every_carried_model_is_collected_or_not_read():
    missing = []
    for label in sorted(EXPORTED_MODELS):
        model = apps.get_model(label)
        if label in {"accounts.User", "makerspaces.Makerspace"}:  # written by their own steps
            continue
        collected = Collected()
        row = _row(model)
        collected.add_row(model, row)
        try:
            _remap(model, row, collected.ids)
        except PrimaryKeyMapUnavailable as exc:
            missing.append(str(exc))
    assert not missing


def test_every_plain_integer_account_column_of_a_carried_model_is_collected():
    for label, name in sorted(RAW_USER_REFERENCE_FIELDS):
        if label not in EXPORTED_MODELS:
            continue
        collected = Collected()
        collected.add_row(apps.get_model(label), {name: 55})
        assert 55 in collected.ids, f"{label}.{name}"


def test_an_audit_actor_named_by_no_other_row_is_dropped_and_not_looked_up():
    model = apps.get_model("audit.AuditLog")

    assert _remap(model, _row(model), set())["actor_id"] is None


def test_the_refusal_names_the_model_and_field_and_no_value():
    model = apps.get_model("makerspaces.MakerspaceMembership")

    with pytest.raises(PrimaryKeyMapUnavailable) as caught:
        _remap(model, {**_row(model), "user_id": 987654}, set())

    assert "makerspaces.MakerspaceMembership." in str(caught.value) and "987654" not in str(caught.value)

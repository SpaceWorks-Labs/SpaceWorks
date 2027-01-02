"""Every concrete account column is either editable or exactly refused at the boundary."""
import pytest
from rest_framework.exceptions import ValidationError

from apps.accounts.models import User
from apps.accounts.serializers_self_service import AccountProfileSerializer

pytestmark = [pytest.mark.area_auth, pytest.mark.area_member_accounts]


def test_every_noneditable_model_field_is_refused_including_new_columns():
    editable = set(AccountProfileSerializer().fields)
    columns = {field.name for field in User._meta.concrete_fields}
    assert editable < columns
    visited = set()
    for name in sorted(columns - editable):
        serializer = AccountProfileSerializer(data={name: "injected"}, partial=True)
        assert serializer.is_valid() is False, name
        assert set(serializer.errors) == {name}
        assert serializer.errors[name].code == "invalid"
        assert str(serializer.errors[name]) == "This field is not member-editable."
        visited.add(name)
    assert visited == columns - editable


def test_every_editable_text_field_enforces_unicode_maximum_next_and_nul():
    fields = AccountProfileSerializer().fields
    visited = set()
    for name, field in fields.items():
        assert field.max_length is not None, (name, "a new editable field needs a bound case")
        limit = field.max_length
        # Character limits count code points; the payload also contains multibyte text.
        assert field.run_validation("é" * limit) == "é" * limit
        with pytest.raises(ValidationError) as maximum:
            field.run_validation("é" * (limit + 1))
        assert [error.code for error in maximum.value.detail] == ["max_length"]
        with pytest.raises(ValidationError) as nul:
            field.run_validation("maker\x00name")
        assert [error.code for error in nul.value.detail] == ["null_characters_not_allowed"]
        visited.add(name)
    assert visited == set(fields)

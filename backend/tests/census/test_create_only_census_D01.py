"""Proof for the create-only classification in ``adapters/d01_create_only``: refused on update, accepted on create."""
import pytest
from rest_framework.exceptions import ValidationError

from tests.census.adapters.d01_create_only import CREATE_ONLY

pytestmark = pytest.mark.area_api_contract


def _serializer(instance):
    from apps.admin_api.serializers_makerspaces import MakerspaceSerializer
    return MakerspaceSerializer(instance=instance)


def test_creation_setup_is_create_only_by_design():
    assert ("MakerspaceSerializer", "creation_setup") in CREATE_ONLY
    value = {"census": 1}
    assert _serializer(None).validate_creation_setup(value) == value
    with pytest.raises(ValidationError) as failure:
        _serializer(object()).validate_creation_setup(value)
    assert failure.value.get_codes() == ["invalid"]
    assert str(failure.value.detail[0]) == "Use setup only when creating a makerspace."

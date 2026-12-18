"""DRF omission is not permission to fabricate writer-owned values."""
from types import SimpleNamespace

import pytest
from rest_framework import serializers

from tests.census.adapters.d07_inputs import payload, validated
from tests.census.adapters.d07_models import field_value
from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter, World

pytestmark = [pytest.mark.area_auth, pytest.mark.area_tenancy]


class OmittedURL(serializers.URLField):
    def run_validation(self, data=serializers.empty):
        raise serializers.SkipField()


class OptionalInput(serializers.Serializer):
    name = serializers.CharField()
    ignored = OmittedURL(required=False)
    id = serializers.IntegerField(read_only=True)


def test_optional_skipfield_is_omitted_and_complete_object_validation_still_runs():
    body, validator = validated(OptionalInput, World(), {}, {"name": "valid"},
                                SimpleNamespace(key="optional-omission"))
    assert body == {"name": "valid"}
    assert validator.validated_data == {"name": "valid"}
    assert payload(OptionalInput(), World(), {"name": "valid"}, optional=True) == {"name": "valid"}
    with pytest.raises(UnsupportedAdapter, match="id: read-only input"):
        payload(OptionalInput(), World(), {"id": 1, "name": "valid"})


def test_required_skipfield_is_a_named_gap_never_an_empty_successful_input():
    class Required(serializers.Serializer):
        address = OmittedURL()
    with pytest.raises(UnsupportedAdapter, match="address: required input has no sample"):
        payload(Required(), World())


def test_optional_omission_does_not_bypass_an_object_validator():
    class RequiredTogether(OptionalInput):
        def validate(self, attrs):
            if "ignored" not in attrs:
                raise serializers.ValidationError("A real address is needed.", code="address_required")
            return attrs
    with pytest.raises(UnsupportedAdapter, match="address_required"):
        validated(RequiredTogether, World(), {}, {"name": "valid"}, SimpleNamespace(key="cross-field"))


def test_noneditable_digest_is_a_writer_gap_instead_of_a_slug_or_unhandled_skipfield():
    from apps.makerspaces.models import MembershipInviteLink
    field = MembershipInviteLink._meta.get_field("code_digest")
    assert field.editable is False
    with pytest.raises(UnsupportedAdapter, match="code_digest: read-only field needs its real writer"):
        field_value(MembershipInviteLink, field, World(), frozenset())


def test_business_code_contracts_are_exact_live_callback_verbs_with_a_declared_code_field():
    from tests.census.inventory_census_D07 import operations
    from tests.census.assertions_census_D07 import success_contract
    from tests.census.success_codes_census_D07 import SUCCESS_CODES
    live = {(op.cls.__module__ + "." + op.cls.__qualname__, op.method): op
            for op in operations() if op.cls}
    assert SUCCESS_CODES.keys() <= live.keys()
    for key, status in SUCCESS_CODES.items():
        declared_status, error_code, fields = success_contract(live[key])
        assert (declared_status, error_code) == (status, None)
        assert "code" in fields


def test_business_code_success_still_requires_exact_status_payload_and_canonical_refusal():
    from apps.operations.views_containers import ContainerDetailView
    from tests.census.assertions_census_D07 import ControlRefused, require_success
    from tests.census.success_codes_census_D07 import control_answer
    op = SimpleNamespace(callback=ContainerDetailView.as_view(), method="GET", key="container")
    response = SimpleNamespace(status_code=200, data={"id": 1, "code": "a" * 32})
    assert require_success(op, response, (200, None, ("id", "code"))) is response
    for status, data in [(403, {"code": "permission_denied", "detail": "Refused"}),
                         (200, {"code": "permission_denied", "detail": "Refused"}),
                         (201, {"id": 1, "code": "a" * 32}), (200, {"id": 1, "code": ""}),
                         (200, {"id": 1}), (200, {"code": "a" * 32})]:
        refused = SimpleNamespace(status_code=status, data=data)
        with pytest.raises(ControlRefused):
            require_success(op, refused, (200, None, ("id", "code")))
    assert control_answer(op, SimpleNamespace(status_code=403, data={"code": "permission_denied"})) == (
        403, "permission_denied")

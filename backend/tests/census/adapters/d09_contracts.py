"""Decoder error oracles from the implementing serializers, not observed output.

ProgrammeError deliberately preserves native revisions/strings in .detail;
get_codes() is not its wire protocol (admission_errors.py). ReplayFailure is a
separate protocol exception caught by replay views. Neither is a server error.
"""
from rest_framework.exceptions import APIException

from apps.events.hackathons.admission_errors import ProgrammeError
from apps.hardware_requests.replay_failures import ReplayFailure
from tests.census.input_inventory_census_D09 import codes


def inherits(value, name):
    return any(cls.__module__ + "." + cls.__qualname__ == name for cls in type(value).__mro__)


def rejection_contract(serializer, *, unknown=False):
    """(status, complete flattened DRF codes, optional domain wire code)."""
    if inherits(serializer, "apps.bookings.serializers_arrival.BookingCredentialSerializer"):
        return 404, ("not_found",), None
    if inherits(serializer, "apps.admin_api.serializers_space_packs.SpacePackSerializer"):
        return 400, ("invalid_pack", "invalid_pack"), "invalid_pack"
    if inherits(serializer, "apps.events.hackathons.admission_inputs.StrictSerializer"):
        return 400, None, "unknown_fields" if unknown else "invalid_input"
    if inherits(serializer, "apps.events.serializers_broadcasts.ClosedSerializer"):
        return 400, ("invalid", "invalid"), "unknown_fields"
    if inherits(serializer, "apps.accounts.saved_details.serializers.SavedVaultClosedSerializer"):
        return 400, ("invalid", "invalid"), "invalid_input"
    if unknown and inherits(serializer, "apps.accounts.serializers_locale.PreferredLocaleUpdateSerializer"):
        return 400, ("unexpected_field",), None
    # 1290 sweep: a refused material key carries its own error and a wire code;
    # backend/apps/machines/views_materials.py:70
    if unknown and inherits(serializer, "apps.machines.views_materials.MaterialSerializer"):
        return 400, ("invalid", "invalid"), "unexpected_field"
    if unknown and inherits(serializer, "apps.hardware_requests.replay_serializers.ReplayEnvelopeSerializer"):
        # Version validation precedes unknown-field validation for this payload.
        return 400, None, "unsupported_operation_version"
    return 400, ("invalid",), None


def assert_error(error, contract):
    status, expected_codes, wire_code = contract
    if isinstance(error, ReplayFailure):
        assert (error.status, error.code) == (status, wire_code)
        assert expected_codes is None
        return
    assert isinstance(error, APIException)
    assert error.status_code == status
    if isinstance(error, ProgrammeError):
        assert expected_codes is None
        assert error.detail["code"] == wire_code
        assert set(error.detail) == {"code", "detail", "fields"}
        if wire_code == "invalid_input":
            assert error.detail["fields"] == {}
        return
    assert codes(error.get_codes()) == expected_codes
    if wire_code is not None:
        assert error.detail["code"] == wire_code


ERRORS = (APIException, ReplayFailure)

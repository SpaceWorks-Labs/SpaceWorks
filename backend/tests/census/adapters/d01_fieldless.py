"""D01 round 8: a serializer with no writable field is a closed decoder, proven by running it.

``EmptyActionSerializer`` / ``WitnessWaiverRequestSerializer`` accept exactly ``{}`` and refuse every key;
``ClaimReviewCommand`` is the OpenAPI oneOf dispatcher whose runtime targets are the sibling variants of the same
route (they carry the real fields), and refuses a body without a known ``mode``.
"""
import pytest
from rest_framework.exceptions import ValidationError

FIELDLESS = {
    ("apps.events.serializers_admin_responses", "EmptyActionSerializer"): True,
    ("apps.maintenance.serializers", "EmptyActionSerializer"): True,
    ("apps.devices.serializers_printers", "StrictSerializer"): True,
    ("apps.admin_api.serializers_member_memberships", "WitnessWaiverRequestSerializer"): True,
    ("apps.event_reimbursements.serializers_finance", "ClaimReviewCommand"): False,  # dispatcher: {} has no mode
}


def fieldless_proof(root):
    """True once the fieldless decoder is a registered closed decoder and its refusals are executed."""
    key = (type(root).__module__, type(root).__qualname__)
    if key not in FIELDLESS:
        return False
    accepts_empty = FIELDLESS[key]
    cls = type(root)
    if accepts_empty:
        assert cls(data={}).to_internal_value({}) == {}
    else:
        with pytest.raises(ValidationError):
            cls(data={}).to_internal_value({})
    with pytest.raises(ValidationError):
        cls(data={"census_unexpected": 1}).to_internal_value({"census_unexpected": 1})
    return True

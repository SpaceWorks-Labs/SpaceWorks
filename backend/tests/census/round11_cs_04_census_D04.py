"""D04 strict loan due-time and inclusive incident-report future tolerance (decision 1396)."""
from datetime import timedelta

import pytest

from tests.census.ad_common_census_D04 import edges, freeze
from tests.census.adapters.d04_callables import callable_case
from tests.census.scenarios_census_D04 import key


def expected_back(invoke, case, patch):
    from rest_framework.exceptions import ValidationError

    end = case.bounds[1]
    attrs = {"expected_back_at": end}
    for at, allowed in zip(edges(case), (True, False, False), strict=True):
        freeze(patch, at)
        if allowed:
            assert invoke(attrs) is None
            assert attrs == {"expected_back_at": end}
        else:
            with pytest.raises(ValidationError) as refusal:
                invoke(attrs)
            assert refusal.value.status_code == 400
            assert refusal.value.detail["code"] == "expected_back_not_future"
            assert refusal.value.get_codes() == {"code": "invalid", "expected_back_at": "invalid"}


def incident_future(invoke, case, patch):
    from rest_framework.exceptions import ValidationError

    from apps.maintenance.incidents.serializers import MemberIncidentReportSerializer

    serializer = MemberIncidentReportSerializer()
    expected = {"occurred_at": case.bounds[1] + timedelta(minutes=5), "title": "Census incident"}
    for at, allowed in zip(edges(case), (False, True, True), strict=True):
        freeze(patch, at)
        if allowed:
            assert invoke(serializer, expected.copy()) == expected
        else:
            with pytest.raises(ValidationError) as refusal:
                invoke(serializer, expected.copy())
            assert refusal.value.status_code == 400
            assert refusal.value.detail["code"] == "occurred_at_in_future"
            assert refusal.value.get_codes() == {"code": "invalid", "occurred_at": "invalid"}


_WITNESSES = (
    ("machines.serializers_actions", "validate_expected_back_at", expected_back),
    ("maintenance.incidents.serializers", "MemberIncidentReportSerializer.validate", incident_future),
)
CASES = {key(module, name): callable_case(key(module, name), witness) for module, name, witness in _WITNESSES}

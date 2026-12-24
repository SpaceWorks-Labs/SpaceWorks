"""line-web-04b r3 F1 (decision 2273): the server refuses a blank plan price, trial or grace, never reads it as 0."""

import pytest
from rest_framework.exceptions import ValidationError

from apps.managed_hosting.serializers import HostingBillingSettingsSerializer, HostingPlanSerializer


@pytest.mark.parametrize("field", ["price_minor", "trial_days"])
@pytest.mark.parametrize("blank", ["", None])
def test_a_blank_plan_price_or_trial_is_refused(field, blank):
    with pytest.raises(ValidationError):
        HostingPlanSerializer().fields[field].run_validation(blank)


@pytest.mark.parametrize("blank", ["", None])
def test_blank_grace_days_are_refused(blank):
    with pytest.raises(ValidationError):
        HostingBillingSettingsSerializer().fields["grace_days"].run_validation(blank)


def test_a_typed_zero_keeps_its_meaning():
    assert HostingPlanSerializer().fields["price_minor"].run_validation(0) == 0

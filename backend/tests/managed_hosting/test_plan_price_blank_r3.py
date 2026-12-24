"""line-web-04b r3 F1 (decision 2273): the server refuses a blank plan price, trial or grace, never reads it as 0."""

import pytest
from rest_framework.exceptions import ValidationError
from rest_framework.fields import SkipField, empty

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


def test_a_new_plan_without_a_price_is_refused_with_a_field_error():
    """Decision 2322: a create that leaves the price out is refused; a PATCH that leaves it out keeps the price."""
    with pytest.raises(ValidationError) as refused:
        HostingPlanSerializer().fields["price_minor"].run_validation(empty)
    assert refused.value.detail == ["This field is required."]
    assert HostingPlanSerializer().fields["price_minor"].required is True
    partial = HostingPlanSerializer(data={"name": "Renamed"}, partial=True)
    with pytest.raises(SkipField):
        partial.fields["price_minor"].validate_empty_values(empty)

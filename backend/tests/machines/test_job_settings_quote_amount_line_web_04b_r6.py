"""Quotes "above an amount" need the amount (line-web-04b-r6 F2): without one the rule meant "above 0"."""

import pytest
from rest_framework.exceptions import ValidationError

from apps.admin_api.views_machine_job_board import JobSettingsSerializer
from apps.machines.models import MakerspaceMachineTypePolicy as Policy


def _check(stored, sent):
    payload = JobSettingsSerializer(Policy(**stored), data=sent, partial=True)
    payload.is_valid(raise_exception=True)
    return payload.validated_data


@pytest.mark.parametrize(("stored", "sent"), [
    ({}, {"quote_mode": "above"}),
    ({}, {"quote_mode": "above", "quote_above_amount": None}),
    ({"quote_mode": "above", "quote_above_amount": "50.00"}, {"quote_above_amount": None}),
])
def test_above_without_an_amount_is_refused(stored, sent):
    with pytest.raises(ValidationError) as refused:
        _check(stored, sent)
    assert "quote_above_amount" in refused.value.detail


@pytest.mark.parametrize(("stored", "sent"), [
    ({}, {"quote_mode": "above", "quote_above_amount": "50.00"}),
    ({"quote_above_amount": "50.00"}, {"quote_mode": "above"}),
    ({"quote_mode": "above", "quote_above_amount": "50.00"}, {"quote_mode": "auto", "quote_above_amount": None}),
    # A rule stored without an amount does not stop a change to the other settings.
    ({"quote_mode": "above"}, {"max_open_jobs": 3}),
])
def test_a_complete_rule_and_other_settings_are_accepted(stored, sent):
    assert set(_check(stored, sent)) == set(sent)

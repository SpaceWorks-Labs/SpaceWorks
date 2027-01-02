"""Limits and field names a write declares in its schema are the ones it enforces (no database)."""
from uuid import uuid4

import pytest

from apps.admin_api.bulk_decision_inputs import MAX_IDS, RegistrationBulkIds
from apps.admin_api.serializers_creation_setup import CreationProfileSerializer
from apps.devices.serializers_adapter import BindingConfigSerializer
from apps.events.hackathons.serializers_config import ConfigInput
from apps.makerspaces.views_memberships import WaiverAcceptRequestSerializer
from apps.operations.report_schedule_holders import ReportScheduleTakeOverSerializer


@pytest.mark.parametrize("serializer, field, most, over", [
    (RegistrationBulkIds, "versions", {str(n): 1 for n in range(1, MAX_IDS + 1)},
     {str(n): 1 for n in range(1, MAX_IDS + 2)}),
    (BindingConfigSerializer, "expected_config", {f"k{n}": 1 for n in range(50)}, {f"k{n}": 1 for n in range(51)}),
    (ReportScheduleTakeOverSerializer, "destination", 2**63 - 1, 2**63),
    (ReportScheduleTakeOverSerializer, "destination", 1, 0),
    (WaiverAcceptRequestSerializer, "version", "x" * 64, "x" * 65),
])
def test_the_limit_is_taken_and_one_more_is_refused(serializer, field, most, over):
    peers = {"ids": [1]} if serializer is RegistrationBulkIds else {}
    good = serializer(data={**peers, field: most})
    assert good.is_valid(), good.errors
    bad = serializer(data={**peers, field: over})
    assert not bad.is_valid() and set(bad.errors) == {field}


def test_the_creation_profile_offers_only_what_creation_takes():
    offered = {name for name, field in CreationProfileSerializer().fields.items() if not field.read_only}
    assert offered == {"timezone", "country", "opening_hours", "default_currency"}


def test_a_refused_rubric_is_named_once():
    command = ConfigInput(data={"operation_id": str(uuid4()), "expected_version": 1, "review_rubric": {"revision": 1}})
    assert not command.is_valid()
    assert [str(text) for text in command.errors["review_rubric"]] == ["Use revision and anchored criteria."]

"""The rows the server writes among adapter events cannot be foreseen or sent by an adapter."""

import uuid

import pytest

from apps.devices import adapter_notifications as notices
from apps.devices.adapters.registry import CAPABILITIES, event_schema


@pytest.mark.parametrize("event_type", ["session.ending_soon", "job.review_needed", notices.OFF_FAILED])
def test_no_adapter_capability_accepts_a_server_event_type(event_type):
    assert event_schema(CAPABILITIES, event_type) == (None, None)


def test_the_operation_id_depends_on_the_server_secret(settings):
    first = notices._server_operation("off-failed:1:None:None")
    assert first == notices._server_operation("off-failed:1:None:None")
    assert first != uuid.uuid5(uuid.NAMESPACE_URL, "adapter-off-failed:1:None:None")
    settings.SECRET_KEY = "another-server-secret-for-this-test-only"
    assert first != notices._server_operation("off-failed:1:None:None")

"""A server failure carries a reference the person can quote and a cross-origin app can read (no database)."""
from django.conf import settings

from apps.evidence.storage import StorageUnavailable
from apps.hardware_requests.exceptions import workflow_exception_handler
from config.request_id import reset_request_id, set_request_id


def test_the_reference_header_is_readable_cross_origin():
    assert "x-request-id" in settings.CORS_EXPOSE_HEADERS


def test_a_mapped_server_failure_names_the_request():
    token = set_request_id("req-503")
    try:
        response = workflow_exception_handler(StorageUnavailable(), {})
    finally:
        reset_request_id(token)
    assert (response.status_code, response.data["request_id"]) == (503, "req-503")
    assert "request_id" not in workflow_exception_handler(StorageUnavailable(), {}).data

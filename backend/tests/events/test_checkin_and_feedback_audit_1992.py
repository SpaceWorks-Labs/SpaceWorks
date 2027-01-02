import hmac
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.db import IntegrityError

from apps.events import services_checkin_sync, services_feedback
from apps.events.exceptions import FeedbackIneligible
from apps.hardware_requests.exceptions import workflow_exception_handler


@pytest.mark.parametrize("constraint", [*sorted(services_checkin_sync.OPERATION_UNIQUE_NAMES), "unrelated_constraint"])
def test_offline_sync_only_treats_operation_uniqueness_as_a_duplicate(constraint):
    from contextlib import nullcontext

    event = SimpleNamespace(status="published", Status=SimpleNamespace(PUBLISHED="published", COMPLETED="completed"))
    item = {"operation_id": uuid4(), "checkin_token": "opaque", "reported_occurred_at": datetime.now(UTC)}
    integrity_error = IntegrityError()
    cause = Exception()
    cause.diag = SimpleNamespace(constraint_name=constraint)
    integrity_error.__cause__ = cause
    with (
        patch.object(services_checkin_sync, "reported_time_is_valid", return_value=True),
        patch.object(services_checkin_sync, "_registration_for", return_value=SimpleNamespace(status="registered")),
        patch.object(services_checkin_sync.transaction, "atomic", side_effect=nullcontext),
        patch.object(services_checkin_sync, "mark_attended_with_event", side_effect=integrity_error),
    ):
        if constraint == "unrelated_constraint":
            with pytest.raises(IntegrityError) as error:
                services_checkin_sync._process(event, item, lease={}, actor=None, source="offline_sync",
                                              session_id=None, station_version=None, used=False)
            assert error.value is integrity_error
        else:
            assert services_checkin_sync._process(
                event, item, lease={}, actor=None, source="offline_sync",
                session_id=None, station_version=None, used=False,
            ) == {"operation_id": item["operation_id"], "outcome": "duplicate_operation"}


def test_non_ascii_confirmation_email_uses_the_existing_ineligible_refusal():
    registration = SimpleNamespace(pk=1, registered_via_makerspace=None, email="jose@example.com")
    event = SimpleNamespace(makerspace=object())
    with (
        patch.object(services_feedback, "_locked_event", return_value=event),
        patch.object(services_feedback, "_locked_survey", return_value=SimpleNamespace(certificate_enabled=True)),
        patch.object(services_feedback, "_submission_ready", return_value=True),
        patch.object(services_feedback, "require_active_member"),
        patch.object(services_feedback.EventRegistration.objects, "select_for_update") as lock,
        patch.object(hmac, "compare_digest", wraps=hmac.compare_digest) as compare,
        pytest.raises(FeedbackIneligible) as error,
    ):
        lock.return_value.filter.return_value.filter.return_value.first.return_value = registration
        services_feedback._submit_identified_locked(event, actor=object(), email="josé@example.com",
                                                     answers={}, registration=registration, prepared=None)

    compare.assert_called_once_with("josé@example.com".encode(), b"jose@example.com")
    response = workflow_exception_handler(error.value, {})
    assert response.status_code == 404
    assert response.data["code"] == "feedback_not_found"

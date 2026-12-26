"""A lock timeout answers "busy, try again" with 503, never a 500; other database errors are not hidden."""
from django.db import OperationalError

from apps.hardware_requests.exceptions import workflow_exception_handler


class _Driver(Exception):
    def __init__(self, pgcode):
        self.pgcode = pgcode


def _error(pgcode):
    try:
        raise OperationalError("canceling statement") from _Driver(pgcode)
    except OperationalError as exc:
        return exc


def test_a_lock_timeout_is_a_busy_answer_that_may_be_sent_again():
    response = workflow_exception_handler(_error("55P03"), {})

    assert (response.status_code, response.data["code"], response["Retry-After"]) == (503, "busy", "2")
    assert "Try again" in str(response.data["detail"])


def test_another_database_failure_stays_an_error():
    assert workflow_exception_handler(_error("08006"), {}) is None

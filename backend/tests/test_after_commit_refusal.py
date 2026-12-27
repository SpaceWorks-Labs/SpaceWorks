"""An error after the commit says "saved", with its own code; nothing invites the person to do it twice."""
import logging
from types import SimpleNamespace

import pytest
from django.db import OperationalError
from django.db.backends.base.base import BaseDatabaseWrapper
from rest_framework.exceptions import PermissionDenied

from apps.hardware_requests.exceptions import workflow_exception_handler


class _Driver(Exception):
    pgcode = "55P03"


def _lock_timeout():
    raise OperationalError("canceling statement") from _Driver()


def _refused():
    raise PermissionDenied("no")


def _broken():
    raise RuntimeError("broker down")


def _after_commit(hook):
    """Run `hook` through Django's own hook runner, as a commit does."""
    connection = SimpleNamespace(run_on_commit=[(set(), hook, False)], validate_no_atomic_block=lambda: None)
    try:
        BaseDatabaseWrapper.run_and_clear_commit_hooks(connection)
    except Exception as exc:
        return exc
    raise AssertionError("the hook must raise")


@pytest.mark.parametrize("hook", [_lock_timeout, _refused, _broken])
def test_an_error_after_the_commit_says_the_change_is_saved(hook, caplog):
    context = {"view": SimpleNamespace(), "request": SimpleNamespace(
        method="POST", resolver_match=SimpleNamespace(route="api/v1/things"))}
    with caplog.at_level(logging.ERROR):
        response = workflow_exception_handler(_after_commit(hook), context)

    assert (response.status_code, response.data["code"]) == (500, "saved_follow_up_delayed")
    assert "Retry-After" not in response and "is saved" in str(response.data["detail"])
    line = next(row for row in caplog.records if row.message == "after_commit_step_failed")
    assert (line.action, line.method, line.route) == ("SimpleNamespace", "POST", "api/v1/things")
    assert line.exc_info[1] is not None


@pytest.mark.parametrize(("hook", "status"), [(_lock_timeout, 503), (_refused, 403)])
def test_the_same_error_before_the_commit_keeps_its_own_answer(hook, status):
    try:
        hook()
    except Exception as exc:
        assert workflow_exception_handler(exc, {}).status_code == status


def test_a_later_error_that_only_handled_an_after_commit_one_is_not_called_saved():
    try:
        try:
            raise _after_commit(_broken)
        except RuntimeError:
            _refused()
    except PermissionDenied as exc:
        assert workflow_exception_handler(exc, {}).status_code == 403

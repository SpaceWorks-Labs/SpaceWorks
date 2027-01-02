"""persona-fx-machines r3 F1: the close-failed refusal reaches the client translated (DB-free).

`ServiceInvalidTransition` becomes the 409 `detail` through `str(exc)` (`hardware_requests/exceptions.py`),
so the message must pass through `gettext` before it is raised.
"""
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from django.db import transaction
from django.utils import translation

from apps.machines import service_workflow_helpers as helpers
from apps.machines.service_errors import ServiceInvalidTransition
from apps.machines.service_workflow_failure import close_failed


def test_the_refusal_to_close_a_job_that_does_not_wait_on_staff_is_translated(monkeypatch):
    monkeypatch.setattr(transaction, "atomic", lambda *args, **kwargs: nullcontext())
    monkeypatch.setattr(helpers, "_assert_request_write_allowed", lambda request: None)
    monkeypatch.setattr(helpers, "_locked_request", lambda request: request)
    monkeypatch.setattr(helpers, "_require_module", lambda makerspace: None)
    monkeypatch.setattr(translation, "gettext", lambda message: f"translated: {message}")
    job = SimpleNamespace(status="accepted", failure_outcome="", makerspace=None)
    with pytest.raises(ServiceInvalidTransition) as refused:
        close_failed(job, actor=None)
    assert str(refused.value) == "translated: Only a failed job that waits on a staff decision can be closed."

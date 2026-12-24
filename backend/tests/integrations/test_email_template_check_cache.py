"""The template list checks each stored text once and within a time limit (B13-r3 F2). Database-free."""
import time
from types import SimpleNamespace

import pytest
from django.core.cache import cache

from apps.admin_api import serializers_email_templates as module


@pytest.fixture
def checks(monkeypatch, settings):
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache",
                                   "LOCATION": "email-template-checks"}}
    cache.clear()
    seen = []
    monkeypatch.setattr(module, "validate_email_template_strings", lambda *strings: seen.append(strings))
    return seen


def _row(subject="Hello"):
    return SimpleNamespace(stream="hardware", audience="requester", key="k", subject=subject,
                           text_body="t", html_body="")


def test_a_stored_text_is_checked_once_and_a_changed_text_again(checks):
    assert [module.template_problem(_row()), module.template_problem(_row())] == ["", ""]
    assert len(checks) == 1
    module.template_problem(_row("Changed"))
    assert len(checks) == 2


def test_past_the_limit_an_unchecked_row_is_unknown_and_a_checked_one_is_still_answered(checks):
    module.template_problem(_row())
    passed = time.monotonic() - 1
    assert module.template_problem(_row(), deadline=passed) == ""
    assert module.template_problem(_row("New"), deadline=passed) is None
    assert len(checks) == 1

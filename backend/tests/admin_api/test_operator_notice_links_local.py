"""An operator mail opens a page that exists on this server (persona-fx-backup F15, decision 2119)."""
from types import SimpleNamespace
from uuid import uuid4

import pytest

from apps.backup import operator_notice


@pytest.fixture
def texts(monkeypatch, settings):
    settings.PUBLIC_APP_BASE_URL = "https://tools.example.org/"
    sent = []
    monkeypatch.setattr(operator_notice.transaction, "on_commit", lambda job, **_more: job())
    monkeypatch.setattr(operator_notice, "notify_superadmins", lambda _subject, text, **_more: sent.append(text) or 1)
    return sent


@pytest.mark.parametrize("proxy, archive_page, drill_page", [
    (False, "https://tools.example.org/admin/platform-data?section=backups",
     "https://tools.example.org/admin/platform-data?section=restore-drills"),
    (True, "https://tools.example.org/control/", "https://tools.example.org/control/"),
])
def test_the_links_follow_the_control_panel_switch(texts, settings, proxy, archive_page, drill_page):
    settings.CONTROL_PLANE_PROXY = proxy
    assert operator_notice.archive_link(SimpleNamespace(pk=uuid4())).startswith(archive_page)
    operator_notice.notify_drill_failed(SimpleNamespace(pk=5, error_code="broken"))
    assert drill_page in texts[0] and ("/control/" in texts[0]) is proxy

"""persona-fx-workshop F8: a TV that nobody paired stops showing its code once the code has expired.

The screen page registers again on a 404, so the expired row must answer 404; a paired screen's
old code date means nothing. Database-free: the real view function runs on unsaved rows."""

from datetime import timedelta
from types import SimpleNamespace as NS

import pytest
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.presence import views_display


@pytest.mark.parametrize(("space", "minutes", "found"), [(None, -1, False), (None, 5, True), (3, -1, True)])
def test_only_an_unpaired_screen_with_an_expired_code_is_not_found(monkeypatch, space, minutes, found):
    row = NS(makerspace_id=space, code_expires_at=timezone.now() + timedelta(minutes=minutes))
    monkeypatch.setattr(views_display.display_pairing, "resolve", lambda token: row)
    monkeypatch.setattr(views_display, "state_for", lambda screen: {"state": "ok"})
    if found:
        assert views_display.state_response("secret").data == {"state": "ok"}
    else:
        with pytest.raises(NotFound):
            views_display.state_response("secret")

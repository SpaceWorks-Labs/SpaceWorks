"""backend-B09-r6 F1: Grafana dashboards ask for the personal-data window like the Metabase ones."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from rest_framework.exceptions import PermissionDenied

from apps.accounts import pii_presentation
from apps.analytics import grafana_live

SCOPE = SimpleNamespace(platform=False, makerspace=SimpleNamespace(pk=4), label="space")


def _row(details):
    return SimpleNamespace(show_member_details=details, grafana_url="https://g.example", grafana_token="t",
                           grafana_org_id=1, get_grafana_token=lambda: "t")


def _open(kind, details, visible):
    entry = {"uid": "u", "mode": "public" if kind == "embed" else "render", "public_token": "p"}
    with patch.object(pii_presentation, "pii_visible", return_value=visible), \
            patch.object(grafana_live, "configured_row", return_value=_row(details)), \
            patch.object(grafana_live, "listed", return_value=entry), patch.object(grafana_live, "_receipt_space"), patch.object(grafana_live, "record"), \
            patch.object(grafana_live.grafana_client, "private_hosts_allowed", return_value=False), \
            patch.object(grafana_live.grafana_client, "fetch", return_value=(200, "image/png", b"png")) as fetch:
        try:
            if kind == "embed":
                grafana_live.embed(SCOPE, object(), "u")
            else:
                grafana_live.render(SCOPE, object(), "u", width=1, height=1, theme="light")
        except PermissionDenied as exc:
            fetch.assert_not_called()
            return exc.detail["code"]
    return "shown"


@pytest.mark.parametrize("kind", ["embed", "render"])
def test_a_dashboard_with_names_needs_the_window(kind):
    assert _open(kind, details=True, visible=False) == "pii_access_required"
    assert _open(kind, details=True, visible=True) == "shown"  # staff, or an open window
    assert _open(kind, details=False, visible=False) == "shown"

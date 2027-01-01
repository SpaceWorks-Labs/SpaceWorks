"""Version & deployment shows which release the server runs (persona-fx-backup F10), without a database."""
from pathlib import Path
from unittest.mock import MagicMock

from django.utils import timezone

from apps.admin_api.serializers_deployment import DeploymentSummarySerializer
from apps.operations import deployment_projection, platform_dashboard

ROOT = Path(__file__).resolve().parents[3]


def test_the_dashboard_carries_the_release_of_this_server(monkeypatch):
    monkeypatch.setattr(deployment_projection, "deployment_projection", lambda **_more: {"scope": "deployment"})
    for name in ("backup_snapshot", "offsite_snapshot", "scheduler_snapshot", "_notification_failures"):
        monkeypatch.setattr(platform_dashboard, name, lambda *_args: None)
    monkeypatch.setattr(platform_dashboard, "EmailLog", MagicMock())
    summary = platform_dashboard._dashboard_summary(timezone.now(), [], {}, {}, [])
    release = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    assert summary["deployment"] == {"scope": "deployment", "backend_version": release}
    assert DeploymentSummarySerializer().fields["backend_version"].required is False

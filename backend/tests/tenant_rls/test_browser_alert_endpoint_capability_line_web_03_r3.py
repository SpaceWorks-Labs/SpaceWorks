"""line-web-03-r3 F4, database-free: the cross-tenant `endpoint_in_use` read runs only inside the registered
`notification_fanout` capability under its own label, and asks only for one endpoint's live rows."""
from contextlib import contextmanager
from types import SimpleNamespace

from apps.notifications import views_browser_alerts
from apps.notifications.browser_alerts import endpoint_hash
from apps.tenant_rls import context
from apps.tenant_rls.capabilities import CAPABILITIES


def test_endpoint_in_use_is_a_pinned_capability_site(monkeypatch):
    seen = []

    @contextmanager
    def capability(name, *, label="", actor_kind="system"):
        seen.append(("enter", name, label))
        yield
        seen.append(("exit", name, label))

    def rows(**lookup):
        seen.append(("filter", lookup))
        return SimpleNamespace(exists=lambda: True)

    monkeypatch.setattr(context, "capability_context", capability)
    monkeypatch.setattr(views_browser_alerts.BrowserAlertSubscription, "objects", SimpleNamespace(filter=rows))
    assert views_browser_alerts.endpoint_in_use("https://fcm.googleapis.com/e") is True
    assert "notification_fanout" in CAPABILITIES
    assert seen == [("enter", "notification_fanout", "browser_alerts.endpoint_in_use"),
                    ("filter", {"endpoint_sha256": endpoint_hash("https://fcm.googleapis.com/e"), "revoked_at__isnull": True}),
                    ("exit", "notification_fanout", "browser_alerts.endpoint_in_use")]

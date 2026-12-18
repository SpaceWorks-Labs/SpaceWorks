import ast
from pathlib import Path

from django.urls import get_resolver, path
from drf_spectacular.generators import SchemaGenerator

from apps.integrations.views_bounce import ProviderBounceWebhookView


def test_lane_services_use_public_non_view_dependencies():
    backend = Path(__file__).resolve().parents[2]
    offenders = []
    for module in ("integrations/services.py", "notifications/legacy_inbox.py"):
        tree = ast.parse((backend / "apps" / module).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom) or not (node.module or "").startswith("apps."):
                continue
            if ".views" in node.module or any(name.name.startswith("_") for name in node.names):
                offenders.append((module, node.lineno, node.module))
    assert offenders == []


def test_messaging_operations_have_plain_openapi_summaries():
    # The provider bounce route is conditional. Include it in the schema check
    # even on deployments where its toggle leaves it unmounted.
    patterns = [*get_resolver().url_patterns, path(
        "test/provider-bounce/<int:makerspace_id>/<str:provider>", ProviderBounceWebhookView.as_view(),
    )]
    schema = SchemaGenerator(patterns=patterns).get_schema(request=None, public=True)
    actual = {operation.get("summary") for operations in schema["paths"].values()
              for operation in operations.values() if isinstance(operation, dict)}
    expected = {
        "Answer the Meta webhook handshake",
        "Receive Meta delivery and reply events",
        "Receive Twilio WhatsApp events",
        "Refresh Twilio template approvals",
        "Read the co-host event email sender",
        "Set the co-host event email sender",
        "Read reminder settings",
        "Change reminder settings",
        "Preview reminder wording",
        "Receive an email bounce report",
        "Receive a provider email bounce",
        "Read platform Firebase web settings",
        "Change platform Firebase web settings",
        "Receive a Twilio SMS callback",
        "Answer the Meta messaging webhook handshake",
        "Receive a Meta messaging callback",
        "List notification suppressions",
        "Add a notification suppression",
        "Remove a notification suppression",
        "Register a native push device",
        "Unregister a native push device",
        "Read notification timing settings",
        "Change notification timing settings",
        "Read member announcement options",
        "Send a member announcement",
        "Read member announcements",
        "Read the browser push public key",
        "Read browser push subscriptions",
        "Subscribe this browser to push alerts",
        "Unsubscribe this browser from push alerts",
        "Start Firebase browser push verification",
        "Unsubscribe from Firebase browser push",
        "Confirm Firebase browser push verification",
        "Read Firebase browser push configuration",
        "Check whether browser push can resume",
        "Check whether browser push can resume in this space",
        "List personal inbox notifications",
        "Count unread personal inbox notifications",
        "Mark a personal inbox notification as read",
        "Mark personal inbox notifications as read",
        "Snooze a personal inbox notification",
        "Archive a personal inbox notification",
        "Restore a personal inbox notification",
        "Read personal notification preferences",
        "Change personal notification preferences",
        "Open an email unsubscribe link",
        "Unsubscribe from optional emails",
    }
    assert expected - actual == set()

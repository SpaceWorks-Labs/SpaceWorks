"""Every name a mail can be written under: its event, or its delivery source."""
import ast
from pathlib import Path

APPS = Path(__file__).resolve().parents[2] / "apps"


def _literals():
    """`event="..."` written straight into a mail call, for the mails no catalogue knows."""
    for path in APPS.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "migrations" in path.parts or ("dispatch_email" not in text and "queue(" not in text):
            continue
        for node in ast.walk(ast.parse(text)):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "id", getattr(node.func, "attr", ""))
            if name not in {"dispatch_email", "queue"}:
                continue
            for keyword in node.keywords:
                if keyword.arg == "event" and isinstance(keyword.value, ast.Constant):
                    yield keyword.value.value


def written_kinds():
    from apps.accounts.authority_notices import EVENTS as ACCOUNT_EVENTS
    from apps.integrations import delivery_sources, email_templates_registry, notification_catalog
    from apps.integrations.governance_notice_delivery import ACTIONS as GOVERNANCE_ACTIONS
    from apps.managed_hosting.billing_notices import KINDS
    names = {key[-1] for key in email_templates_registry.REGISTRY}
    names.update(event for events in notification_catalog.FEATURE_EVENTS.values() for event in events)
    names.update(delivery_sources.SOURCES, ACCOUNT_EVENTS, GOVERNANCE_ACTIONS, _literals())
    names.update(f"hosting_invoice_{kind}" for kind in KINDS)
    return names

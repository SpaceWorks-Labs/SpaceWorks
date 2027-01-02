"""Every name a mail can be written under: its event, or its delivery source."""
from functools import lru_cache
from pathlib import Path

from tests.integrations.late_mail_scan import scan

APPS = Path(__file__).resolve().parents[2] / "apps"

# Mail calls whose event the scan cannot read, by (module, function), with the events each can write.
# ``CATALOGUE`` stands for any event of the notification catalogue.
CATALOGUE = "catalogue"
UNREADABLE = {
    ("apps.accounts.authority_notice_signals", "after"): "access_restored access_restricted",
    ("apps.accounts.security_alert_delivery", "deliver"):
        "security_login_new_device security_password_changed security_mfa_changed security_account_locked "
        "security_email_changed",
    ("apps.bookings.notification_owner_mailbox", "notify_owner"): CATALOGUE,
    ("apps.hardware_requests.direct_loan_returns", "return_direct_loan"):
        "partially_returned returned closed_with_issue",
    ("apps.hardware_requests.self_checkout_returns", "return_tool"):
        "partially_returned returned closed_with_issue",
    ("apps.hardware_requests.notifications", "notify_request_returned"):
        "partially_returned returned closed_with_issue",
    ("apps.hardware_requests.notifications_p2_contact", "notify_owner"): CATALOGUE,
    # ``dispatch_email(**values)``: the values are read where they are built (``dict(to_email=...)``).
    ("apps.integrations.mail_outcome", "send_now"): "ticket_pay_link shop_order_receipt",
    ("apps.integrations.messaging.views_test", "post"): CATALOGUE,
    ("apps.integrations.notification_api_delivery", "post"): CATALOGUE,
    ("apps.integrations.notification_builtin", "send_builtin"): CATALOGUE,
    ("apps.integrations.notify_legs", "_send_email_leg"): CATALOGUE,
    ("apps.managed_hosting.billing_notices", "notify"):
        "hosting_invoice_issued hosting_invoice_due_soon hosting_invoice_overdue hosting_invoice_paid "
        "hosting_invoice_voided",
    # Sends what ``direct_mail_unless_routed`` was given; its callers are read.
    ("apps.operations.notifications_p2", "send"): "",
    ("apps.organizations.authority_notices", "optional"): "authority_granted authority_summary",
    ("apps.space_controls.schedule_mail", "_send_reminder_locked"):
        "space_control_archive_reminder space_control_purge_reminder",
}

# How many unreadable mail calls a listed function holds, when it is not one. A further call added to a listed
# function must be noticed too.
CALLS = {("apps.operations.notifications_p2", "send"): 2}  # the built values, then their send


@lru_cache(maxsize=1)
def scanned():
    """(events read from the mail calls, unreadable calls per (module, function))."""
    sources = {}
    for path in APPS.rglob("*.py"):
        if "migrations" not in path.parts:
            module = ".".join(("apps", *path.relative_to(APPS).with_suffix("").parts))
            sources[module.removesuffix(".__init__")] = path.read_text(encoding="utf-8")
    return scan(sources)


def catalogue_events():
    from apps.integrations import notification_catalog
    return {event for events in notification_catalog.FEATURE_EVENTS.values() for event in events}


def named_events():
    """The events the ``UNREADABLE`` list names."""
    return {name for value in UNREADABLE.values() if value != CATALOGUE for name in value.split()}


def written_kinds():
    from apps.accounts.authority_notices import EVENTS as ACCOUNT_EVENTS
    from apps.integrations import delivery_sources, email_templates_registry
    from apps.integrations.governance_notice_delivery import ACTIONS as GOVERNANCE_ACTIONS
    from apps.managed_hosting.billing_notices import KINDS
    names = {key[-1] for key in email_templates_registry.REGISTRY}
    names.update(catalogue_events(), delivery_sources.SOURCES, ACCOUNT_EVENTS, GOVERNANCE_ACTIONS)
    names.update(scanned()[0], named_events())
    names.update(f"hosting_invoice_{kind}" for kind in KINDS)
    return names

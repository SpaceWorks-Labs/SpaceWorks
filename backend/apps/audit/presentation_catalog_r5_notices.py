"""Notice-authority audit actions: label only, because their metadata names recipients."""

from django.utils.translation import gettext_noop

from .presentation_catalog_types import P

ENTRIES = (
    P("notification.intent_created", gettext_noop("Notification queued")),
    P("account.authority_notice_queued", gettext_noop("Authority-change notice queued")),
    P("account.platform_authority_granted", gettext_noop("Platform authority granted")),
    P("loan.lifecycle_confirmed", gettext_noop("Loan lifecycle notice confirmed")),
    P("machine.authority_notice_queued", gettext_noop("Machine authority notice queued")),
    P("payments.account_change_notice_queued", gettext_noop("Payment account warning queued")),
    P("managed_hosting.billing_contacts_updated", gettext_noop("Hosting billing contacts updated")),
)

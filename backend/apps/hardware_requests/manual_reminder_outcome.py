"""What one staff reminder really did for the borrower (decision 2131): sent, waiting to be sent, or nobody.

Read from the rows that one send made, so the screen never claims more than happened. A copy that only staff
get is not a reminder.
"""
from apps.accounts import rbac
from apps.accounts.principal_guards import is_anonymous_requester
from apps.integrations.models import EmailLog
from apps.integrations.models_contract import NotificationDelivery, NotificationEnvelope
from apps.integrations.notification_resolution import resolve

from .notifications_p2_contact import KIND, OWNER_KIND

SENT, WAITING, UNREACHABLE = "sent", "waiting", "unreachable"
REASONS = ("no_contact", "no_email", "cannot_receive")


def send_state(makerspace_id, send_id):
    def scoped(queryset):
        return rbac.scope_notification_policy(queryset, makerspace_id=makerspace_id)

    envelopes = list(scoped(NotificationEnvelope.objects.all()).filter(
        audience="requester", dedup_key__contains=f":manual:{send_id}:requester:"))
    logs = scoped(EmailLog.objects.all())
    mail = [*logs.filter(source_kind=KIND, source_metadata__send=send_id).values_list("status", "email_retryable"),
            *logs.filter(source_kind=OWNER_KIND, source_id__in=[row.pk for row in envelopes])
            .values_list("status", "email_retryable")]
    deliveries = list(scoped(NotificationDelivery.objects.all()).filter(envelope__in=envelopes)
                      .exclude(state__in=("failed", "skipped")).values_list("state", flat=True))
    if any(status == "sent" for status, _ in mail) or set(deliveries) & {"accepted", "sent", "delivered", "read"}:
        return SENT
    if any(status in ("pending", "sending") or (status == "failed" and retry) for status, retry in mail) or deliveries:
        return WAITING
    # Not fanned out yet: it is waiting only if some channel would take it.
    if any(row.processed_at is None and resolve(row) for row in envelopes):
        return WAITING
    return UNREACHABLE


def unreachable_reason(loan):
    if loan.anonymous_idempotency_key_fingerprint:
        confirmed = loan.requester_contact_verified and loan.requester_contact_email
        return "cannot_receive" if confirmed else "no_contact"
    requester = loan.requester
    if requester.is_tenant_dump_stub or is_anonymous_requester(requester):
        return "no_contact"
    return "cannot_receive" if requester.email else "no_email"

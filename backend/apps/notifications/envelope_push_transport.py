"""One device call, live policy recheck, sanitized errors and fenced token cleanup."""
import logging
from functools import partial

from django.utils import timezone

from apps.integrations.push import send_device_push
from apps.integrations.push_fcm import PushProviderError
from apps.integrations.push_payload import push_data, short_body, short_title
from .envelope_push_leases import complete
from .member_push_policy import device_allowed, recipient_allowed
from .push_space import settle
from apps.integrations.constants import ENVELOPE_DELIVERY_MAX_ATTEMPTS

logger = logging.getLogger(__name__)


def send_child(envelope, rendered, settings_row, device, inbox, target, token, event_key):
    # A claim is not authorization: logout/deletion/rotation can win after enqueue.
    device.refresh_from_db()
    device.device_grant.refresh_from_db()
    device.device_grant.registration.refresh_from_db()
    if not recipient_allowed(envelope) or not device_allowed(device, envelope):
        settle(envelope.makerspace_id, partial(
            complete, target, token, status="skipped", error="live_eligibility_changed"))
        return
    try:
        data = push_data(event_id=event_key, makerspace_id=envelope.makerspace_id,
                         feature=envelope.feature, event=envelope.event,
                         inbox_row_id=inbox.pk if inbox else None, link=rendered.get("link", ""),
                         makerspace=envelope.makerspace)
        # v3 (#116): the notice's own subject is the title; the space is the iOS thread.
        title = short_title(rendered.get("subject") or envelope.makerspace.name)
        sent = send_device_push(settings_row, device, title, short_body(rendered.get("text", "")), data)
        # Not recorded because the space closed: the claim runs out and is held as unknown, so it is never sent twice.
        settle(envelope.makerspace_id, partial(
            complete, target, token, status="sent" if sent else "skipped",
            error="" if sent else "provider_not_configured"))
    except Exception as exc:
        invalid = isinstance(exc, PushProviderError) and exc.invalid_token
        # Shared adapters wrap network failures. Only their explicit configuration
        # or HTTP rejection results prove that this call was not accepted.
        known = isinstance(exc, PushProviderError) and str(exc) in {
            "FCM configuration is unavailable.", "FCM authorization failed.",
            "APNs configuration is unavailable.", "FCM delivery failed.", "APNs delivery failed.",
        }
        ambiguous = not invalid and not known
        # A dead token is a terminal fact about this destination, never a transient one.
        retry = known and not invalid and target.filter(attempts__lt=ENVELOPE_DELIVERY_MAX_ATTEMPTS).exists()
        def record():
            changed = complete(target, token, status="held" if ambiguous else "failed",
                               retryable=retry, error="invalid_token" if invalid else
                               "unknown_provider_outcome" if ambiguous else "provider_rejected")
            if changed and invalid:
                # A registration can rotate/reassign while the provider is in
                # flight. Invalidate only the exact destination that was attempted.
                type(device).objects.filter(pk=device.pk, makerspace_id=device.makerspace_id,
                    user_id=device.user_id, device_grant_id=device.device_grant_id,
                    token_fingerprint=device.token_fingerprint, provider=device.provider,
                    environment=device.environment).update(active=False, invalidated_at=timezone.now())
            return changed
        settle(envelope.makerspace_id, record)
        logger.warning("envelope_push_failed", extra={
            "push_device_id": device.pk, "invalid_token": invalid, "ambiguous": ambiguous,
            "failure_type": type(exc).__name__,
        })

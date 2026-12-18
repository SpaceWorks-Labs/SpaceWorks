"""Document attempts share the envelope's quota, claim and retry budget."""
from apps.operations.cloud_jobs.contracts import BudgetExpired, GuardLost

from .messaging.legacy_probe import (
    WHATSAPP_PROBE_DEADLINE, assert_before_cutoff, probe_deadline_passed,
)
from .notification_attachment_sources import (
    DocumentDeliveryError, attachment_references, render_attachment,
    attachment_source_boundary,
)
from .notification_providers import ProviderResult
from .notification_slack_http import message_text
from .notification_wa_dispatch import track_message_dispatch


def send_document(provider, delivery, rendered):
    envelope = delivery.envelope
    if getattr(delivery, "channel", None) == "whatsapp":
        envelope.refresh_from_db(fields=["routing_snapshot"])
        assert_before_cutoff(envelope.routing_snapshot.get(WHATSAPP_PROBE_DEADLINE))
    try:
        references = attachment_references(envelope)
        if not references:
            return provider.send(delivery, rendered)
        with attachment_source_boundary(references[0], makerspace_id=delivery.makerspace_id,
                recipient_id=envelope.recipient_id):
            return _send_attachment(provider, delivery, rendered, references[0])
    except DocumentDeliveryError as exc:
        return ProviderResult(False, retryable=True, error_code=str(exc), dispatched=False)


def _send_attachment(provider, delivery, rendered, reference):
    filename, pdf, _ = render_attachment(reference, makerspace_id=delivery.makerspace_id,
        recipient_id=delivery.envelope.recipient_id)
    send = getattr(provider, "send_document", None)
    caption = message_text(rendered) if getattr(delivery, "channel", None) == "telegram" else rendered.get("text", "")
    result = (send(delivery, filename=filename, pdf_bytes=pdf, caption=caption)
              if send else ProviderResult(False, error_code="unsupported", dispatched=False))
    # A timeout can mean the provider already sent the PDF. Sending text here
    # would duplicate the notice and hide the uncertain upload in delivery health.
    if not result.accepted and not result.retryable and not result.ambiguous:
        whatsapp = getattr(delivery, "channel", None) == "whatsapp"
        if whatsapp and result.dispatched:
            if probe_deadline_passed(delivery.envelope.routing_snapshot):
                return result
            with track_message_dispatch() as dispatch:
                try:
                    fallback = provider.send(delivery, rendered)
                except (BudgetExpired, GuardLost):
                    raise
                except Exception:
                    if dispatch.dispatched:
                        raise
                    return result
            return fallback if fallback.dispatched else result
        if whatsapp:
            assert_before_cutoff(delivery.envelope.routing_snapshot.get(WHATSAPP_PROBE_DEADLINE))
        return provider.send(delivery, rendered)
    return result

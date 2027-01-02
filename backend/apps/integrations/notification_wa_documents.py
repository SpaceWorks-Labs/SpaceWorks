"""WhatsApp document attempts preserve template and provider callback identity rules."""
import logging
from dataclasses import replace
from functools import partial

from apps.operations.cloud_jobs.contracts import BudgetExpired, GuardLost

from .messaging.legacy_probe import WHATSAPP_PROBE_DEADLINE, ProbeDeadlineExpired, assert_before_cutoff
from .notification_document_transport import personal_destination, validate_document
from .notification_providers import ProviderResult
from .notification_slack_http import ProviderFailure
from .notification_wa_window import in_session_window

logger = logging.getLogger(__name__)


def _document_result(prepare):
    try:
        prepared = prepare()
    except (BudgetExpired, GuardLost, ProbeDeadlineExpired):
        # Stop the entire delivery, including its text fallback.
        raise
    except ProviderFailure as exc:
        logger.warning("notification.chat_request_failed", extra={
            "channel": "whatsapp", "operation": "request", "error_code": exc.result.error_code})
        return replace(exc.result, dispatched=False)
    except Exception:
        logger.warning("Notification provider operation refused", extra={
            "channel": "whatsapp", "operation": "request", "error_code": "provider_error"})
        return ProviderResult(False, retryable=True, error_code="provider_error", dispatched=False)
    return prepared if isinstance(prepared, ProviderResult) else prepared()


def meta_document(provider, delivery, *, filename, pdf_bytes, caption):
    def prepare():
        from .notification_wa_meta_http import credentials, failure, graph, send_message
        from .notification_wa_meta_reference import client_reference
        from .notification_wa_meta_templates import (
            DOCUMENT_HEADER, bound_template, refresh_templates_for_send, template_content,
        )
        config, endpoint, envelope = provider.configuration, delivery.endpoint, delivery.envelope
        cutoff = getattr(envelope, "routing_snapshot", {}).get(WHATSAPP_PROBE_DEADLINE)
        assert_before_cutoff(cutoff)
        personal_destination(config, delivery)
        validate_document(filename, pdf_bytes)
        if not provider._live_target(endpoint):
            return failure("invalid_endpoint")
        binding = None
        template_event = envelope.event + ".document"
        locale = envelope.context.get("locale", "en")
        if not in_session_window(endpoint):
            approval = refresh_templates_for_send(config, cutoff=cutoff)
            if not approval.accepted:
                return replace(approval, dispatched=False)
            binding = bound_template(config, template_event, envelope.audience, locale,
                feature=envelope.feature)
            if binding is None or DOCUMENT_HEADER not in binding.variables:
                return failure("unsupported")
        # Template approval performs external I/O: withdrawal or rotation wins
        # before the private bytes are uploaded, as well as before sharing.
        personal_destination(config, delivery)
        if not provider._live_target(endpoint):
            return failure("invalid_endpoint")
        assert_before_cutoff(cutoff)
        values = credentials(config)
        result, upload = graph(config, "POST", f"{values['phone_number_id']}/media",
            files={"file": (filename, pdf_bytes, "application/pdf")},
            form={"messaging_product": "whatsapp", "type": "application/pdf"}, cutoff=cutoff)
        if not result.accepted:
            return replace(result, dispatched=False)
        media_id = upload["id"]
        assert_before_cutoff(cutoff)
        if not provider._live_target(endpoint):
            return failure("invalid_endpoint")
        if binding:
            content = template_content(binding, envelope.context, media_id=media_id, filename=filename)
            if content is None:
                return failure("unsupported")
        elif in_session_window(endpoint):
            content = {"type": "document", "document": {"id": media_id,
                "filename": filename, "caption": str(caption)[:1024]}}
        else:
            # The window can close during upload; text fallback uses its own template.
            return failure("unsupported")
        reference = client_reference(config, delivery)
        content["biz_opaque_callback_data"] = reference

        def send():
            result = send_message(config, endpoint.destination, content, cutoff=cutoff)
            if not binding or result.error_code != "template_required" or result.ambiguous:
                return result
            try:
                approval = refresh_templates_for_send(config, cutoff=cutoff, force=True)
            except ProbeDeadlineExpired:
                return result
            if not approval.accepted or not provider._live_target(endpoint):
                return result
            refreshed = bound_template(config, template_event, envelope.audience, locale,
                feature=envelope.feature)
            if refreshed is None or DOCUMENT_HEADER not in refreshed.variables:
                return result
            retry = template_content(refreshed, envelope.context, media_id=media_id, filename=filename)
            if retry is None:
                return result
            retry["biz_opaque_callback_data"] = reference
            try:
                return send_message(config, endpoint.destination, retry, cutoff=cutoff)
            except ProbeDeadlineExpired:
                return result

        return send
    return _document_result(prepare)


def twilio_document(provider, delivery, *, filename, pdf_bytes, caption):
    def prepare():
        from .notification_media import issue_grant
        from .notification_wa_twilio_templates import template_payload
        config, endpoint, envelope = provider.configuration, delivery.endpoint, delivery.envelope
        assert_before_cutoff(getattr(envelope, "routing_snapshot", {}).get(WHATSAPP_PROBE_DEADLINE))
        personal_destination(config, delivery)
        validate_document(filename, pdf_bytes)
        if not provider.active() or not provider.valid_endpoint(endpoint):
            return ProviderResult(False, error_code="invalid_endpoint", dispatched=False)
        context = envelope.context
        # A placeholder determines binding availability without issuing a bearer yet.
        payload = None
        if not in_session_window(endpoint):
            payload = template_payload(config, envelope.event + ".document", envelope.audience,
                context.get("locale", "en"), context, document_url="placeholder.pdf", feature=envelope.feature)
            if payload is None:
                return ProviderResult(False, error_code="unsupported", dispatched=False)
        grant_url = issue_grant(delivery)
        credentials = provider.credentials()
        if not grant_url.startswith(credentials.public_base_url + "/"):
            return ProviderResult(False, error_code="not_configured", dispatched=False)
        if payload:
            payload = template_payload(config, envelope.event + ".document", envelope.audience,
                context.get("locale", "en"), context,
                document_url=grant_url[len(credentials.public_base_url) + 1:], feature=envelope.feature)
            if payload is None:
                return ProviderResult(False, error_code="unsupported", dispatched=False)
        elif in_session_window(endpoint):
            payload = {"MediaUrl": grant_url, "Body": str(caption)[:1024]}
        else:
            return ProviderResult(False, error_code="unsupported", dispatched=False)
        personal_destination(config, delivery)
        if not provider.active() or not provider.valid_endpoint(endpoint):
            return ProviderResult(False, error_code="invalid_endpoint", dispatched=False)
        return partial(provider._send, endpoint.destination, payload, delivery)
    return _document_result(prepare)

"""Personal WhatsApp adapter. Import/registration never reads DB or contacts Twilio."""
from django.utils.translation import gettext
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .messaging.legacy_probe import WHATSAPP_PROBE_DEADLINE, assert_before_cutoff
from .notification_providers import ProviderResult, register_provider
from .notification_wa_twilio_config import ConfigurationError, callback_url, phone, validate_credentials
from .notification_wa_twilio_http import send_message
from .notification_wa_twilio_templates import template_payload
from .notification_wa_window import in_session_window


class TwilioWhatsAppProvider:
    def __init__(self, configuration):
        self.configuration = configuration

    def credentials(self):
        try:
            return validate_credentials(self.configuration.get_credentials())
        except Exception:
            raise ConfigurationError("not_configured") from None

    def active(self):
        from apps.makerspaces.platform import module_enabled
        from apps.makerspaces.servability import is_servable
        config = self.configuration
        return (config.channel == "whatsapp" and config.provider == "twilio" and config.enabled
                and config.personal_enabled and bool(config.integration_identity)
                and is_servable(config.makerspace) and module_enabled(config.makerspace, "whatsapp")
                and not config.activation_hold)

    def valid_endpoint(self, endpoint, envelope=None):
        config = self.configuration
        from .models_endpoints import NotificationEndpoint
        from .security_purpose import owner_allowed
        if not isinstance(endpoint, NotificationEndpoint):
            return False
        from .notification_addressed import endpoint_sendable
        from django.core.exceptions import ObjectDoesNotExist
        generation, identity = config.generation, config.integration_identity
        try:
            config.refresh_from_db()
            endpoint.refresh_from_db()
        except ObjectDoesNotExist:
            return False
        return bool(config.generation == generation and config.integration_identity == identity
            and endpoint_sendable(config, endpoint) and endpoint.configuration_id == config.pk
            and endpoint.makerspace_id == config.makerspace_id and endpoint.channel == "whatsapp"
            and endpoint.provider == "twilio" and endpoint.integration_generation == config.generation
            and endpoint.integration_identity == config.integration_identity
            and endpoint.verification_state == "verified" and endpoint.verified_at
            and endpoint.consented_at and not endpoint.revoked_at
            and owner_allowed(config.makerspace, endpoint.user_id, envelope))

    def _send(self, destination, payload, delivery=None):
        cutoff = None
        try:
            credentials = self.credentials()
            payload = {**payload, "To": "whatsapp:" + phone(destination)}
            if credentials.messaging_service_sid:
                payload["MessagingServiceSid"] = credentials.messaging_service_sid
            if credentials.sender:
                payload["From"] = "whatsapp:" + credentials.sender
            if delivery is not None:
                payload["StatusCallback"] = callback_url(self.configuration, credentials, "status", delivery.pk)
                cutoff = getattr(delivery.envelope, "routing_snapshot", {}).get(WHATSAPP_PROBE_DEADLINE)
            result = send_message(credentials, payload, cutoff=cutoff)
            if result.error_code in {"blocked", "invalid_endpoint"}:
                from .messaging.stops import suppress_recipient
                from .messaging.protections import recipient_hash
                from .notification_sender import configuration_sender_key
                suppress_recipient("whatsapp", configuration_sender_key(self.configuration),
                    recipient_hash("phone", phone(destination)),
                    reason="provider_opt_out" if result.error_code == "blocked" else "permanent_failure")
            return result
        except ConfigurationError as exc:
            return ProviderResult(False, error_code=str(exc), sanitized_error=str(exc), dispatched=False)

    def send(self, delivery, rendered):
        assert_before_cutoff(getattr(delivery.envelope, "routing_snapshot", {}).get(WHATSAPP_PROBE_DEADLINE))
        try:
            # Unreadable credentials also make the canonical sender unreadable, which the eligibility gate
            # below would report as an invalid recipient; say what is actually wrong, and send nothing.
            self.credentials()
        except ConfigurationError as exc:
            return ProviderResult(False, error_code=str(exc), sanitized_error=str(exc), dispatched=False)
        from .notification_resolution import eligible, target_eligible
        if not eligible(delivery.envelope) or not target_eligible(delivery.envelope, "whatsapp", delivery.endpoint):
            return ProviderResult(False, error_code="invalid_endpoint", dispatched=False)
        config = self.configuration
        endpoint = delivery.endpoint
        if (not self.active() or not self.valid_endpoint(endpoint, delivery.envelope)
                or delivery.makerspace_id != config.makerspace_id or delivery.channel != "whatsapp"
                or delivery.provider != "twilio" or delivery.integration_generation != config.generation
                or delivery.integration_identity != config.integration_identity
                or delivery.envelope.makerspace_id != config.makerspace_id
                or delivery.envelope.recipient_id != endpoint.user_id):
            return ProviderResult(False, error_code="invalid_endpoint", dispatched=False)
        if in_session_window(endpoint):
            from .notification_projection import whatsapp_text
            body = whatsapp_text(delivery.envelope)
            if body is None:
                return ProviderResult(False, error_code="template_required", dispatched=False)
            if not isinstance(body, str) or not body.strip() or len(body) > 4096:
                return ProviderResult(False, error_code="provider_error", dispatched=False)
            payload = {"Body": body}
        else:
            from .notification_projection import whatsapp_template_context
            envelope = delivery.envelope
            context = whatsapp_template_context(envelope)
            if context is None:
                return ProviderResult(False, error_code="template_required", dispatched=False)
            payload = template_payload(config, envelope.event, envelope.audience,
                envelope.context.get("locale", "en"), context, feature=envelope.feature)
            if payload is None:
                return ProviderResult(False, error_code="template_required", dispatched=False)
        return self._send(endpoint.destination, payload, delivery)

    def send_document(self, delivery, *, filename, pdf_bytes, caption):
        from .notification_wa_documents import twilio_document
        return twilio_document(self, delivery, filename=filename, pdf_bytes=pdf_bytes, caption=caption)

    def verify_callback(self, request):
        from .notification_wa_twilio_callbacks import verify_callback
        try:
            return verify_callback(self.configuration, self.credentials(), request)
        except ConfigurationError:
            return None

    def start_challenge(self, challenge, code):
        config = self.configuration
        if (not self.active() or challenge.configuration_id != config.pk
                or challenge.makerspace_id != config.makerspace_id
                or challenge.integration_generation != config.generation
                or challenge.integration_identity != config.integration_identity
                or challenge.consumed_at or challenge.expires_at <= timezone.now()):
            raise ValidationError({"channel": gettext("Account linking is unavailable.")})
        if not challenge.candidate_destination:
            return {"instructions": f"Message the WhatsApp business number with: {code}"}
        from .notification_cutover import sending_allowed, CutoverClosed
        if not sending_allowed():
            raise CutoverClosed()
        payload = template_payload(config, "notification_opt_in", "member", "en", {"code": code})
        import json
        if (payload is None or code not in json.loads(payload["ContentVariables"]).values()
                or not self._send(challenge.candidate_destination, payload).accepted):
            raise ValidationError({"channel": gettext("The opt-in template could not be sent.")})
        return {"instructions": "Reply to the WhatsApp business sender with the verification code to connect."}

    def test(self, target):
        if not self.active() or not self.valid_endpoint(target):
            return ProviderResult(False, error_code="invalid_endpoint", dispatched=False)
        payload = template_payload(self.configuration, "notification_test", "member", "en", {})
        if payload is None:
            return ProviderResult(False, error_code="template_required", dispatched=False)
        return self._send(target.destination, payload)


def register():
    register_provider("whatsapp", "twilio", TwilioWhatsAppProvider)

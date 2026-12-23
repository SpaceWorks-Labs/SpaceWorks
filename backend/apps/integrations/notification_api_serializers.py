"""Frozen Phase-1a HTTP shapes; credentials and destinations are never readable."""
from django.utils.translation import gettext, gettext_lazy
from collections.abc import Mapping
from rest_framework import serializers
from drf_spectacular.utils import extend_schema_field, extend_schema_serializer

from .models_contract import NotificationDelivery
from .models_endpoints import ChannelConfiguration, NotificationEndpoint, PERSONAL_CHAT_CHANNELS, WhatsAppTemplate
from .notification_enums import NotificationChannel, NotificationFeature
from apps.core.input_bounds import MaxItemsValidator


class StrictSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        if not isinstance(data, Mapping):
            return super().to_internal_value(data)
        unknown = set(data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError({key: "Unknown field." for key in unknown})
        return super().to_internal_value(data)


@extend_schema_serializer(component_name="ContractWhatsAppTemplate")
class TemplateSerializer(serializers.ModelSerializer):
    feature = serializers.ChoiceField(choices=NotificationFeature.values, required=False)
    event = serializers.CharField(max_length=64, help_text="Document text uses document_issued; PDF templates use "
        "document_issued.document for receipts, credit notes and bills. Both bindings may coexist.")
    audience = serializers.ChoiceField(choices=["staff", "requester", "member"])
    template_name = serializers.RegexField(r"^[A-Za-z0-9_.:-]{1,255}$")
    variables = serializers.ListField(child=serializers.CharField(max_length=64), max_length=30,
        help_text="Safe context keys include document_kind and document_number. Meta PDF templates start with "
        "__document_header__; Twilio PDF templates include __document_media__ bound to a fixed-origin media URL. "
        "Approval is verified with the provider; browser writes cannot approve templates.")

    def validate(self, attrs):
        names = attrs.get("variables", [])
        from .notification_projection import whatsapp_binding_allowed
        if not whatsapp_binding_allowed(attrs["event"], attrs["audience"], names, attrs.get("feature", "")):
            raise serializers.ValidationError({"variables": gettext("Use reviewed context keys for this event and audience.")},
                code="unreviewed_projection")
        markers = {"__document_header__", "__document_media__"} & set(names)
        if markers and (len(markers) != 1 or len(names) != len(set(names))
                or attrs.get("event") != "document_issued.document" or attrs.get("audience") == "staff"
                or "__document_header__" in markers and names[0] != "__document_header__"):
            raise serializers.ValidationError({"variables": gettext("Use one personal document media binding; "
                "Meta's document header must be the first variable.")})
        return attrs

    class Meta:
        model = WhatsAppTemplate
        fields = ["feature", "event", "audience", "locale", "template_name", "variables", "approved", "needs_review"]
        read_only_fields = ["needs_review"]
        extra_kwargs = {"audience": {"required": True}, "approved": {"read_only": True}}


class CallbackURLsSerializer(serializers.Serializer):
    inbound_url = serializers.URLField(required=False, help_text="Twilio SMS or WhatsApp inbound callback URL.")
    status_url = serializers.URLField(required=False, help_text="Twilio SMS status callback URL.")
    status_url_template = serializers.CharField(required=False,
        help_text="Twilio WhatsApp status URL with {delivery_id}; the sender supplies the concrete URL per message.")
    webhook_url = serializers.URLField(required=False, help_text="Meta WhatsApp verification and signed batch callback URL.")


@extend_schema_serializer(component_name="ContractChannel")
class ChannelSerializer(serializers.ModelSerializer):
    credentials_set = serializers.SerializerMethodField()
    templates = TemplateSerializer(many=True, read_only=True)
    callback_urls = serializers.SerializerMethodField(help_text="Read-only signed ingress URLs derived from the saved provider, sender and generation; empty for incomplete configurations.")

    @extend_schema_field(CallbackURLsSerializer)
    def get_callback_urls(self, obj):
        from .notification_callback_urls import callback_urls
        return callback_urls(obj)

    def get_credentials_set(self, obj) -> bool:
        return bool(obj.credentials)

    class Meta:
        model = ChannelConfiguration
        fields = ["channel", "enabled", "room_enabled", "personal_enabled", "provider", "email_fallback",
                  "integration_identity", "generation", "quotas", "credentials_set", "templates",
                  "use_platform_sender", "sender_key", "credential_version", "activation_hold", "callback_urls"]


@extend_schema_serializer(component_name="ContractQuota")
class QuotaSerializer(StrictSerializer):
    daily_limit = serializers.IntegerField(min_value=1, max_value=100000, required=False)
    recipient_daily_limit = serializers.IntegerField(min_value=1, max_value=10000, required=False)


@extend_schema_serializer(component_name="ContractChannelPatch")
class ChannelPatchSerializer(StrictSerializer):
    use_platform_sender = serializers.BooleanField(required=False)
    activation_hold = serializers.BooleanField(required=False, help_text="Clear only after reviewing the imported sender configuration.")
    enabled = serializers.BooleanField(required=False)
    room_enabled = serializers.BooleanField(required=False)
    personal_enabled = serializers.BooleanField(required=False)
    email_fallback = serializers.BooleanField(required=False)
    provider = serializers.ChoiceField(choices=["telegram", "slack", "mattermost", "discord", "twilio", "meta", "builtin", "webhook"], required=False)
    integration_identity = serializers.CharField(max_length=255, required=False)
    credentials = serializers.DictField(child=serializers.CharField(max_length=8000), required=False, write_only=True, validators=[MaxItemsValidator(50)])
    quotas = QuotaSerializer(required=False)
    templates = TemplateSerializer(many=True, required=False, max_length=100)  # validate_templates refuses more than 100
    install = serializers.BooleanField(required=False, write_only=True, help_text=(
        "Mattermost and Discord only, sent with `credentials`: the provider verifies the bot first, then settings, "
        "credentials and the installation identity are saved in one transaction with one audit entry. A refused "
        "installation answers 400 `provider_error` and saves nothing. Omitted: no provider check (unchanged)."))

    def validate_credentials(self, value):
        if len(value) > 20 or any(len(key) > 64 for key in value):
            raise serializers.ValidationError(gettext("At most 20 credential fields with names up to 64 characters."))
        return value

    def validate_templates(self, value):
        if len(value) > 100:
            raise serializers.ValidationError(gettext("At most 100 template bindings."))
        identities = [(v["event"], v["audience"], v.get("locale", "en"), v.get("feature", "")) for v in value]
        if len(set(identities)) != len(identities):
            raise serializers.ValidationError(gettext("Duplicate template binding."))
        return value


@extend_schema_serializer(component_name="ContractEndpoint")
class EndpointSerializer(serializers.ModelSerializer):
    effective_valid = serializers.SerializerMethodField()

    def get_effective_valid(self, obj) -> bool:
        from .notification_resolution import endpoint_current
        return endpoint_current(obj)

    class Meta:
        model = NotificationEndpoint
        fields = ["id", "channel", "provider", "integration_generation", "verification_state", "verified_at",
                  "consented_at", "consent_version", "revoked_at", "created_at", "effective_valid"]


@extend_schema_serializer(component_name="ContractChannelPage")
class ChannelPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = ChannelSerializer(many=True)


class OAuthReturnSerializer(serializers.Serializer):
    challenge_id = serializers.IntegerField()
    expires_at = serializers.DateTimeField()


@extend_schema_serializer(component_name="ContractEndpointPage")
class EndpointPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = EndpointSerializer(many=True)
    oauth_return = OAuthReturnSerializer(read_only=True, required=False)


@extend_schema_serializer(component_name="ContractChallengeStart")
class ChallengeStartSerializer(StrictSerializer):
    channel = serializers.ChoiceField(choices=PERSONAL_CHAT_CHANNELS)
    consent = serializers.BooleanField()
    consent_version = serializers.CharField(max_length=32)
    phone_number = serializers.RegexField(r"^\+[1-9][0-9]{6,14}$", required=False, write_only=True)

    def validate_consent(self, value):
        if not value:
            raise serializers.ValidationError(gettext("Explicit messaging consent is required."))
        return value


@extend_schema_serializer(component_name="ContractChallenge")
class ChallengeSerializer(serializers.Serializer):
    challenge_id = serializers.IntegerField()
    expires_at = serializers.DateTimeField()
    connect_url = serializers.URLField(required=False)
    instructions = serializers.CharField(required=False)
    oauth_state = serializers.CharField(required=False)


@extend_schema_serializer(component_name="ContractProofVerify")
class ProofVerifySerializer(StrictSerializer):
    # Opaque signed/OAuth response for provider verifier. Never accepts destination ids.
    code = serializers.CharField(max_length=2048, required=False)
    state = serializers.CharField(max_length=512, required=False)


@extend_schema_serializer(component_name="ContractSelection")
class SelectionSerializer(StrictSerializer):
    from .notification_event_preferences import EventChoiceSerializer, QuietHoursField
    event_overrides = serializers.DictField(child=serializers.BooleanField(), required=False,
                                            validators=[MaxItemsValidator(500)])
    quiet_hours = QuietHoursField(required=False,
        help_text=gettext_lazy("Optional {start: HH:MM, end: HH:MM, timezone: IANA name}. Empty clears. Inbox records immediately; optional push/SMS/WhatsApp wait until quiet hours end. Security confirmations never defer."))
    events = EventChoiceSerializer(many=True, read_only=True)
    category = serializers.ChoiceField(choices=NotificationFeature.values)
    channels = serializers.ListField(child=serializers.ChoiceField(choices=[c for c in NotificationChannel.values if c != "webhook"]), max_length=9)
    email_fallback = serializers.BooleanField(default=True)
    available_channels = serializers.ListField(child=serializers.CharField(), read_only=True)

    def validate(self, attrs):
        from .notification_event_preferences import validate
        if "event_overrides" in attrs:
            validate(attrs["category"], attrs["event_overrides"])
        return attrs

    def validate_channels(self, value):
        if len(set(value)) != len(value):
            raise serializers.ValidationError(gettext("Duplicate channel."))
        return value

    def validate_quiet_hours(self, value):
        from .notification_personal_quiet import validate
        return validate(value)


@extend_schema_serializer(component_name="ContractPreferences")
class PreferencesSerializer(StrictSerializer):
    from .notification_event_preferences import EventChoiceSerializer
    preferences = SelectionSerializer(many=True, max_length=500)
    platform_events = EventChoiceSerializer(many=True, read_only=True)
    platform_preferences = serializers.DictField(child=serializers.BooleanField(), required=False,
                                                  validators=[MaxItemsValidator(50)])

    def validate_platform_preferences(self, value):
        from apps.accounts.platform_notice_preferences import validate
        return validate(value)

    def validate_preferences(self, value):
        if len(value) > len(NotificationFeature.values) or len({p["category"] for p in value}) != len(value):
            raise serializers.ValidationError(gettext("Duplicate or too many categories."))
        return value


class ContractDeliverySerializer(serializers.ModelSerializer):
    envelope_id = serializers.IntegerField(read_only=True)
    event = serializers.CharField(source="envelope.event")
    feature = serializers.CharField(source="envelope.feature")

    class Meta:
        model = NotificationDelivery
        fields = ["id", "envelope_id", "channel", "state", "attempt_count", "next_attempt_at", "last_error",
                  "retryable", "event", "feature", "created_at", "updated_at"]


@extend_schema_serializer(component_name="ContractDeliveryPage")
class DeliveryPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = ContractDeliverySerializer(many=True)


class ContractTestSerializer(StrictSerializer):
    feature = serializers.ChoiceField(choices=NotificationFeature.values, required=False)
    event = serializers.CharField(max_length=64, required=False)
    channel = serializers.ChoiceField(choices=NotificationChannel.values)
    endpoint_id = serializers.IntegerField(min_value=1, required=False)
    room_id = serializers.IntegerField(min_value=1, required=False)

    def validate(self, attrs):
        if attrs.get("channel") == "whatsapp" and (not attrs.get("endpoint_id") or attrs.get("room_id")):
            raise serializers.ValidationError(gettext("WhatsApp tests require your own verified endpoint."))
        if attrs.get("channel") == "sms":
            if attrs.get("endpoint_id") or attrs.get("room_id"):
                raise serializers.ValidationError(gettext("SMS tests target your own verified phone only."))
            return attrs
        if bool(attrs.get("endpoint_id")) == bool(attrs.get("room_id")):
            raise serializers.ValidationError(gettext("Choose exactly one endpoint or room."))
        return attrs


@extend_schema_serializer(component_name="ContractProviderResult")
class ProviderResultSerializer(serializers.Serializer):
    accepted = serializers.BooleanField()
    provider_id = serializers.CharField()
    retryable = serializers.BooleanField()
    error_code = serializers.CharField()
    sanitized_error = serializers.CharField()


@extend_schema_serializer(component_name="ContractRevoked")
class RevokedSerializer(serializers.Serializer):
    revoked = serializers.BooleanField()

"""Optional event choices share the category's authority and cannot enable a channel."""
from django.utils.translation import gettext, gettext_lazy
from rest_framework import serializers

from apps.core.input_bounds import MaxItemsValidator


class SourceDescriptorSerializer(serializers.Serializer):
    source_kind = serializers.CharField()
    event = serializers.CharField()
    audience = serializers.CharField()
    media = serializers.ListField(child=serializers.CharField())
    rooms = serializers.BooleanField()
    unsupported_reason = serializers.CharField()
    label = serializers.CharField(required=False)
    key = serializers.CharField(required=False)
    timing = serializers.ChoiceField(choices=["immediate", "deferred", "digest"], required=False)
    quiet_hours = serializers.BooleanField(required=False)
    digest = serializers.CharField(required=False)
    default_on = serializers.BooleanField(required=False)
    cooldown_seconds = serializers.IntegerField(required=False)
    escalation_seconds = serializers.IntegerField(required=False)
    policy_owner = serializers.CharField(required=False)
    recipient_policy = serializers.CharField(required=False)
    transport = serializers.CharField(required=False)


class SupportChannelSerializer(serializers.Serializer):
    channel = serializers.CharField()
    available = serializers.BooleanField()
    reason = serializers.CharField(allow_blank=True)


class EventSupportSerializer(serializers.Serializer):
    version = serializers.IntegerField()
    reviewed = serializers.BooleanField()
    channels = SupportChannelSerializer(many=True)
    reason = serializers.CharField(allow_blank=True)


class EventChoiceSerializer(serializers.Serializer):
    key = serializers.CharField()
    enabled = serializers.BooleanField()
    mandatory = serializers.BooleanField()
    reason = serializers.CharField(allow_blank=True)
    support = EventSupportSerializer(read_only=True, required=False)
    sources = SourceDescriptorSerializer(many=True, read_only=True, required=False,
        help_text=gettext_lazy("Source and audience qualified programme descriptors, supported media, timing and unsupported-media reason."))


def validate(category, value):
    from .notification_catalog import FEATURE_EVENTS
    from .security_purpose import ALERT_EVENTS
    if (not isinstance(value, dict) or set(value) - set(FEATURE_EVENTS.get(category, ()))
            or category == "api_access" and set(value) & (ALERT_EVENTS | {"security_account_locked"})):
        raise serializers.ValidationError(gettext("Choose event keys from this notification category."))
    if any(type(v) is not bool for v in value.values()):
        raise serializers.ValidationError(gettext("Event choices must be boolean values."))
    from .notification_policy_support import required_email
    if any(not enabled and required_email(category, event) for event, enabled in value.items()):
        raise serializers.ValidationError(gettext("Required email notices cannot be disabled."))
    return value


def choices(space, user, category):
    from .notification_catalog import FEATURE_EVENTS
    from .notification_personal_policy import preference_for
    saved = preference_for(space, user, category)
    values = getattr(saved, "event_overrides", {}) if saved else {}
    from .security_purpose import ALERT_EVENTS
    from .notification_policy_support import descriptors, required_email, support
    from .notification_availability import available_channels
    available = set(available_channels(space, category))
    return [{"key": key, "enabled": True if required_email(category, key) else values.get(key, True),
             "mandatory": required_email(category, key),
             "reason": gettext("Required email notices cannot be disabled.") if required_email(category, key) else "",
             "support": support(space, user, category, key, available=available),
             "sources": [{**item, **({"label": gettext(item["label"])} if "label" in item else {})}
                         for item in descriptors(category, key)]}
            for key in FEATURE_EVENTS.get(category, ())
            if not (category == "api_access" and key in ALERT_EVENTS | {"security_account_locked"})]


def platform_choices(user):
    from .notification_catalog import PLATFORM_EVENTS
    from apps.accounts.platform_notice_preferences import cells
    reason = gettext("Required for account security. Sent to verified media; legal suppression and revoked consent still apply.")
    mailbox = gettext("Required for account security. Sent to your verified email address; legal suppression still applies.")
    billing = gettext("Hosting billing is managed by the platform; authorized billing contacts receive these notices.")
    from .notification_catalog_governance import descriptor
    governance = gettext("Platform governance notices use current authorized recipients and the independent platform sender.")
    return [{"key": key, "enabled": True, "mandatory": True,
             "reason": governance if descriptor(key) else mailbox if key == "account.security_account_locked"
                 else reason if item["mandatory"] else billing,
             "sources": [descriptor(key)] if descriptor(key) else []}
            for key, item in PLATFORM_EVENTS.items()] + cells(user)


# Schema-only field annotations retain the strict runtime validators on the owning serializer.
from drf_spectacular.utils import extend_schema_field


@extend_schema_field({"oneOf": [
    {"type": "object", "maxProperties": 0},
    {"type": "object", "required": ["start", "end", "timezone"], "additionalProperties": False,
     "properties": {"start": {"type": "string", "pattern": r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$"},
                    "end": {"type": "string", "pattern": r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$"},
                    "timezone": {"type": "string", "maxLength": 100}}}]})
class QuietHoursField(serializers.JSONField):
    # {} or {"start", "end", "timezone"}.
    default_validators = [MaxItemsValidator(3)]


class OperationalWordingSerializer(serializers.Serializer):
    subject = serializers.CharField(max_length=200, required=False)
    body = serializers.CharField(max_length=10000, required=False)


@extend_schema_field({"type": "object", "maxProperties": 500, "additionalProperties": {
    "type": "array", "maxItems": 50, "uniqueItems": True, "items": {"type": "integer", "minimum": 1}}})
class SummaryRecipientsField(serializers.DictField):
    default_validators = [MaxItemsValidator(500)]


class OperationalNoticeSettingsSerializer(serializers.Serializer):
    cooldown_seconds = serializers.IntegerField(min_value=3600, max_value=86400, required=False)
    escalation_seconds = serializers.IntegerField(min_value=86400, max_value=604800, required=False)
    templates = serializers.DictField(child=OperationalWordingSerializer(), required=False)
    space_summaries = SummaryRecipientsField(child=serializers.ListField(
        child=serializers.IntegerField(min_value=1), max_length=50), required=False,
        help_text=gettext_lazy("Keys are space IDs. Absent selects current managers; empty suppresses optional summaries. Saved IDs only narrow current authority. Mandatory quota mail is independent."))


@extend_schema_field(OperationalNoticeSettingsSerializer)
class OperationalNoticeSettingsField(serializers.JSONField):
    default_validators = [MaxItemsValidator(50)]

from django.utils.translation import gettext, gettext_lazy
from rest_framework import serializers
from drf_spectacular.utils import extend_schema_field
from .notification_money_timing import DEFAULTS, QUEUES
from apps.core.input_bounds import MaxItemsValidator


@extend_schema_field({"type": "object", "additionalProperties": False, "properties": {
    key: {
        "type": "object", "additionalProperties": False,
        "properties": {"digest": {"type": "boolean"}} if key in QUEUES else {
            "offsets": {
                "type": "array", "maxItems": 4, "uniqueItems": True,
                "items": {
                    "type": "integer",
                    "minimum": 3600 if key == "event_payout.details_reminder" else -2592000,
                    "maximum": 2592000 if key == "event_payout.details_reminder" else -3600,
                },
            },
        },
    }
    for key in sorted(DEFAULTS.keys() | QUEUES)
}})
class MoneyTimingOptionsField(serializers.JSONField):
    default_validators = [MaxItemsValidator(100)]  # one key per money event and queue


class TimingPolicySerializer(serializers.Serializer):
    quiet_start = serializers.TimeField()
    quiet_end = serializers.TimeField()
    channels = serializers.ListField(child=serializers.ChoiceField(choices=(
        'email', 'telegram', 'slack', 'mattermost', 'discord', 'native_push', 'webhook', 'sms', 'whatsapp',
    )), max_length=9)
    digest_at = serializers.TimeField()
    daily_digest_default = serializers.BooleanField(required=False)
    available_event_options = serializers.ListField(child=serializers.CharField(), read_only=True)
    event_options = MoneyTimingOptionsField(required=False, help_text=gettext_lazy("Optional G04/G05 policy keyed by event. Reminder offsets are signed seconds: negative before deadline, positive after payout creation (1 hour to 30 days, at most four). Queue digest applies only to email-only selections and needs notifications.digests."))

    def validate_event_options(self, value):
        from .notification_money_timing import validate
        return validate(value)
    bounce_secret = serializers.CharField(write_only=True, required=False, allow_blank=True,
                                          min_length=32, max_length=200)
    bounce_configured = serializers.BooleanField(read_only=True)

    def validate(self, values):
        for key in ('quiet_start', 'quiet_end', 'digest_at'):
            clock = values.get(key)
            if clock and (clock.tzinfo or clock.second or clock.microsecond):
                raise serializers.ValidationError({key: gettext('Use local hours and minutes only.')})
        return values

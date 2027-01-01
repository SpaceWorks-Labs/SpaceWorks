from rest_framework import serializers

from apps.integrations.notification_catalog import FEATURE_EVENTS
from apps.notifications.models_inbox import NotificationInboxRow
from apps.notifications.preferences import PERSONAL_CHANNELS
from apps.payments.payout_session import own_payout_session

# Personal event notices whose text can hold the person's own payout, prize share or travel support amount.
PAYOUT_NOTICES = ("prize_payout_recorded", "prize_split_changed", "reimbursement.")


class InboxSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationInboxRow
        fields = ("id", "feature", "event", "title", "summary", "link", "read_at", "snoozed_until", "archived_on",
                  "created_at")
        read_only_fields = fields

    def to_representation(self, row):
        """Decision 2458: these notices state what the person is paid, so a token or an API client gets no text.
        A caller that passes no request is treated as a token."""
        data = super().to_representation(row)
        request = self.context.get("request")
        if row.feature == "events" and row.event.startswith(PAYOUT_NOTICES) and (
                request is None or not own_payout_session(request)):
            data["summary"] = ""
        return data


class InboxPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = InboxSerializer(many=True)


class CountSerializer(serializers.Serializer):
    count = serializers.IntegerField()


class ReadAllSerializer(serializers.Serializer):
    updated = serializers.IntegerField()


class PreferenceWriteSerializer(serializers.Serializer):
    feature = serializers.ChoiceField(choices=tuple(FEATURE_EVENTS))
    channel = serializers.ChoiceField(choices=PERSONAL_CHANNELS)
    enabled = serializers.BooleanField()
    daily_digest = serializers.BooleanField(required=False)


class PreferenceCellSerializer(PreferenceWriteSerializer):
    available = serializers.BooleanField()
    mandatory_events = serializers.ListField(child=serializers.CharField())


class PreferenceResponseSerializer(serializers.Serializer):
    cells = PreferenceCellSerializer(many=True)


class UnsubscribeResultSerializer(serializers.Serializer):
    detail = serializers.CharField()

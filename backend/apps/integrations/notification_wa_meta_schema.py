"""OpenAPI-only webhook shapes; runtime parsing always follows raw HMAC validation."""
from rest_framework import serializers

from apps.core.input_bounds import MaxItemsValidator


class MetaMetadataSerializer(serializers.Serializer):
    phone_number_id = serializers.CharField(max_length=256)


class MetaProviderErrorSerializer(serializers.Serializer):
    code = serializers.IntegerField(min_value=0, max_value=2147483647)


class MetaStatusSerializer(serializers.Serializer):
    id = serializers.CharField(max_length=256)
    status = serializers.ChoiceField(choices=["sent", "delivered", "read", "failed"])
    recipient_id = serializers.CharField(required=False, max_length=256)
    timestamp = serializers.CharField(required=False, max_length=256)
    errors = MetaProviderErrorSerializer(many=True, required=False, max_length=20)


class MetaMessageSerializer(serializers.Serializer):
    id = serializers.CharField(max_length=256)
    from_ = serializers.CharField(source="from", max_length=256)
    timestamp = serializers.CharField(max_length=256)
    type = serializers.CharField(max_length=256)
    text = serializers.DictField(child=serializers.CharField(max_length=4096), required=False,
                                 validators=[MaxItemsValidator(20)])
    button = serializers.DictField(child=serializers.CharField(max_length=4096), required=False,
                                 validators=[MaxItemsValidator(20)])

    def get_fields(self):
        fields = super().get_fields()
        fields["from"] = fields.pop("from_")
        fields["from"].source = None
        return fields


class MetaUserPreferenceSerializer(serializers.Serializer):
    wa_id = serializers.CharField(max_length=256)
    category = serializers.CharField(max_length=256)
    value = serializers.CharField(max_length=256)
    timestamp = serializers.CharField(required=False, max_length=256)


class MetaValueSerializer(serializers.Serializer):
    messaging_product = serializers.ChoiceField(choices=["whatsapp"])
    metadata = MetaMetadataSerializer()
    messages = MetaMessageSerializer(many=True, required=False, max_length=1000)
    statuses = MetaStatusSerializer(many=True, required=False, max_length=1000)
    user_preferences = MetaUserPreferenceSerializer(many=True, required=False, max_length=1000)


class MetaChangeSerializer(serializers.Serializer):
    field = serializers.ChoiceField(choices=["messages", "user_preferences"])
    value = MetaValueSerializer()


class MetaEntrySerializer(serializers.Serializer):
    id = serializers.CharField(max_length=256, help_text="Configured WhatsApp Business Account ID.")
    changes = MetaChangeSerializer(many=True, max_length=20)


class MetaWebhookSerializer(serializers.Serializer):
    object = serializers.ChoiceField(choices=["whatsapp_business_account"])
    entry = MetaEntrySerializer(many=True, max_length=100)

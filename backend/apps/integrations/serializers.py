from rest_framework import serializers
from apps.core.input_bounds import MaxItemsValidator, bounded_json_dict


class TelegramWebhookSerializer(serializers.Serializer):
    update_id = serializers.IntegerField(required=False, min_value=0, max_value=9223372036854775807)
    callback_query = bounded_json_dict(50, required=False)
    message = serializers.JSONField(required=False, validators=[MaxItemsValidator(50)])


class TelegramTestAlertSerializer(serializers.Serializer):
    makerspace_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)
    message = serializers.CharField(default="Space Works test alert.", max_length=4096)

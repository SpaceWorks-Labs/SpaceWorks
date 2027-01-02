from rest_framework import serializers


class StationPinSerializer(serializers.Serializer):
    pin = serializers.RegexField(r"^\d{8}$", write_only=True)


class StationRotateSerializer(serializers.Serializer):
    create_only = serializers.BooleanField(
        required=False, default=False,
        help_text="Optional. Create the first PIN only: a station that already has one answers 409 station_pin_exists.",
    )

    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        unknown = set(data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError({field: "Unexpected field." for field in unknown})
        return value


class StationRevealSerializer(serializers.Serializer):
    current_password = serializers.CharField(trim_whitespace=False, write_only=True, max_length=4096)


class StationStatusSerializer(serializers.Serializer):
    configured = serializers.BooleanField()
    enabled = serializers.BooleanField(required=False)
    public_token = serializers.UUIDField(required=False)
    version = serializers.IntegerField(required=False)
    station_url = serializers.URLField(required=False)
    rotated_at = serializers.DateTimeField(required=False)


class StationRotationSerializer(serializers.Serializer):
    pin = serializers.CharField()
    public_token = serializers.UUIDField()
    version = serializers.IntegerField()
    station_url = serializers.URLField()


class StationRevealResponseSerializer(serializers.Serializer):
    pin = serializers.CharField()
    version = serializers.IntegerField()

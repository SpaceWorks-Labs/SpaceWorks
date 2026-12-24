from django.utils.translation import gettext
from rest_framework import serializers


class TypedNameSerializer(serializers.Serializer):
    """The operator types the space's name; the view passes the space as ``makerspace``."""

    confirm = serializers.CharField(max_length=255, help_text="The exact name of the space.")

    def validate_confirm(self, value):
        if value != self.context["makerspace"].name.strip():
            raise serializers.ValidationError(gettext("Type the exact name of the space to confirm."))
        return value


class EndPauseSerializer(TypedNameSerializer):
    fencing_token = serializers.IntegerField(min_value=0)


class SourcePauseSerializer(serializers.Serializer):
    state = serializers.ChoiceField(choices=("open", "paused", "migrated_out"))
    can_reopen = serializers.BooleanField()
    reason = serializers.ChoiceField(choices=("", "migrated_out", "running", "held"))
    lease_expires_at = serializers.DateTimeField(allow_null=True)
    fencing_token = serializers.IntegerField()

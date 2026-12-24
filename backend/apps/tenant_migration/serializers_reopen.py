from django.utils.translation import gettext
from rest_framework import serializers


class TypedNameSerializer(serializers.Serializer):
    """The operator types the space's name; the view passes the space as ``makerspace``."""

    confirm = serializers.CharField(max_length=255, help_text="The exact name of the space.")

    def validate_confirm(self, value):
        if value != self.context["makerspace"].name.strip():
            raise serializers.ValidationError(gettext("Type the exact name of the space to confirm."))
        return value

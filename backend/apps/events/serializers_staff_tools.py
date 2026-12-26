from django.utils.translation import gettext
from rest_framework import serializers
from apps.core.closed_input import refuse_body
from apps.core.input_bounds import MaxItemsValidator

from apps.events.feedback_templates import FEEDBACK_TEMPLATES


class StrictSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        if not isinstance(data, dict):
            refuse_body(self, gettext("Expected an object."))
        unknown = set(data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError({key: "Unexpected field." for key in sorted(unknown)})
        return super().to_internal_value(data)


class EventDuplicateSerializer(StrictSerializer):
    attach_series = serializers.BooleanField(default=False, required=False)


from .serializers_registration_form import RegistrationFormInput


class RegistrationAnswersSerializer(RegistrationFormInput, StrictSerializer):
    retain_operation_id = True
    custom_answers = serializers.JSONField(allow_null=True, required=False, validators=[MaxItemsValidator(200)])


class RegistrationApproveSerializer(StrictSerializer):
    expected_version = serializers.IntegerField(
        min_value=1, required=False,
        help_text="The `version` of the registration whose answers were read. When it changed since, 409 `stale_version`.")


class FeedbackTemplateSerializer(StrictSerializer):
    template = serializers.ChoiceField(choices=tuple(FEEDBACK_TEMPLATES))


class TicketPublicFieldsSerializer(serializers.Serializer):
    status = serializers.CharField(read_only=True)
    title = serializers.CharField(read_only=True)
    description = serializers.CharField(read_only=True)
    starts_at = serializers.DateTimeField(read_only=True)
    ends_at = serializers.DateTimeField(read_only=True)
    location = serializers.CharField(read_only=True)
    public_token = serializers.UUIDField(read_only=True)
    timezone_name = serializers.CharField(read_only=True)


class MemberEventTicketSerializer(serializers.Serializer):
    registration_id = serializers.IntegerField(read_only=True)
    status = serializers.CharField(read_only=True)
    event = TicketPublicFieldsSerializer(read_only=True)
    ticket_png_available = serializers.BooleanField(read_only=True)

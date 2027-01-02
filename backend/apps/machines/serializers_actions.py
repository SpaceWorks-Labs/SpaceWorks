from decimal import Decimal

from django.utils import timezone
from django.utils.translation import gettext
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.machines.models_usage import MachineDocument
from apps.machines.serializers_machines import MachineSerializer

EXPECTED_BACK_HELP = "When supplied, this must be in the future (400 expected_back_not_future)."


def validate_expected_back_at(attrs):
    expected_back_at = attrs.get("expected_back_at")
    if expected_back_at is not None and expected_back_at <= timezone.now():
        raise serializers.ValidationError({
            "code": "expected_back_not_future",
            "expected_back_at": gettext("Expected back time must be in the future."),
        })


class MachineListResponseSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    results = MachineSerializer(many=True)


class SetStatusSerializer(serializers.Serializer):
    status = serializers.CharField(max_length=20)
    # The downtime ledger (machines.maintenance): why it is down and when it should be back.
    reason = serializers.CharField(required=False, allow_blank=True, max_length=300, default="")
    expected_back_at = serializers.DateTimeField(
        required=False, allow_null=True, default=None, help_text=EXPECTED_BACK_HELP)

    class Meta:
        validators = [validate_expected_back_at]


class MachineAffectedBookingSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()
    status = serializers.CharField()


class MachineStatusResultSerializer(MachineSerializer):
    """persona-fx-machines F1: the machine, plus the bookings its going out of service affects.

    Listed only to staff holding `manage_bookings` (who decide on them), as on the service-state
    page; empty otherwise and on every transition that is not into a downtime state."""
    affected_bookings = serializers.SerializerMethodField()

    class Meta(MachineSerializer.Meta):
        fields = [*MachineSerializer.Meta.fields, "affected_bookings"]

    @extend_schema_field(MachineAffectedBookingSerializer(many=True))
    def get_affected_bookings(self, machine):
        rows = getattr(machine, "affected_bookings", None) or []
        return MachineAffectedBookingSerializer(rows, many=True).data


class MachinePublicitySerializer(serializers.Serializer):
    is_public = serializers.BooleanField()


class LogUsageSerializer(serializers.Serializer):
    member = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    started_at = serializers.DateTimeField(required=False, allow_null=True)
    hours = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.01'),
    )
    note = serializers.CharField(max_length=255, allow_blank=True, required=False)


class AssignOperatorSerializer(serializers.Serializer):
    user_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)
    access_level = serializers.CharField(max_length=16)


class LogErrorSerializer(serializers.Serializer):
    severity = serializers.CharField(max_length=16)
    message = serializers.CharField(max_length=2000)


class DocumentPresignSerializer(serializers.Serializer):
    """Declare size in bytes; PUT-only storage requires it (400 upload_size_required)."""
    size = serializers.IntegerField(required=False, min_value=1)
    filename = serializers.CharField(max_length=255)
    content_type = serializers.CharField(max_length=100, allow_blank=True)
    doc_type = serializers.ChoiceField(choices=MachineDocument.DocType.choices, required=False)


class DocumentFinalizeSerializer(serializers.Serializer):
    object_key = serializers.CharField(max_length=255)
    doc_type = serializers.ChoiceField(choices=MachineDocument.DocType.choices)
    original_filename = serializers.CharField(max_length=255)

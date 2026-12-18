from django.utils.translation import gettext
from decimal import Decimal
from collections.abc import Mapping
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from apps.payments.money_fields import MoneyField
from rest_framework.settings import api_settings

from apps.maintenance.serializers_cost import MaintenanceCostFields

from apps.maintenance.models import (
    MaintenanceLog,
    MaintenanceLogDocument,
    MaintenanceSchedule,
)


class StrictFieldsSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        if not isinstance(data, Mapping):
            # Serializer.errors wraps this as a ReturnDict, so object-level
            # errors must have a mapping shape rather than a bare error list.
            raise serializers.ValidationError(
                {api_settings.NON_FIELD_ERRORS_KEY: [gettext("Expected an object.")]}
            )
        unexpected = set(data) - set(self.fields)
        if unexpected:
            raise serializers.ValidationError(
                {field: gettext("Unexpected field.") for field in sorted(unexpected)}
            )
        return super().to_internal_value(data)


class MaintenanceScheduleWriteSerializer(StrictFieldsSerializer):
    description = serializers.CharField(max_length=20000)
    interval_days = serializers.IntegerField(min_value=1)
    next_due = serializers.DateField()
    trigger = serializers.ChoiceField(choices=["days", "usage", "both"], required=False)
    usage_hours = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"), allow_null=True, required=False)
    job_count = serializers.IntegerField(min_value=1, allow_null=True, required=False)
    anchor = serializers.ChoiceField(choices=MaintenanceSchedule.Anchor.choices, required=False)
    blocks_use = serializers.BooleanField(required=False, help_text="Lock the machine out once this schedule is "
                                                                      "overdue past the type's grace days.")


class MaintenanceScheduleSerializer(serializers.ModelSerializer):
    machine_id = serializers.IntegerField(read_only=True)
    created_by_id = serializers.IntegerField(allow_null=True, read_only=True)
    overdue = serializers.SerializerMethodField()

    class Meta:
        model = MaintenanceSchedule
        fields = (
            "id", "machine_id", "description", "interval_days", "next_due", "anchor", "trigger", "usage_hours", "job_count", "meter_started_at", "blocks_use",
            "is_active", "created_by_id", "created_at", "updated_at", "overdue",
        )
        read_only_fields = fields

    @extend_schema_field(serializers.BooleanField())
    def get_overdue(self, obj):
        from .meters import meter_due
        return bool(obj.is_active and ((obj.trigger in ("days", "both") and obj.next_due < self.context["today"]) or meter_due(obj)))


class MaintenanceLogDocumentSerializer(serializers.ModelSerializer):
    log_id = serializers.IntegerField(read_only=True)
    uploaded_by_id = serializers.IntegerField(allow_null=True, read_only=True)

    class Meta:
        model = MaintenanceLogDocument
        fields = (
            "id", "log_id", "object_key", "size_bytes", "original_filename", "content_type",
            "uploaded_by_id", "created_at",
        )
        read_only_fields = fields


class MaintenanceLogSerializer(serializers.ModelSerializer):
    machine_id = serializers.IntegerField(read_only=True)
    performed_by_id = serializers.IntegerField(allow_null=True, read_only=True)
    documents = MaintenanceLogDocumentSerializer(many=True, read_only=True)

    class Meta:
        model = MaintenanceLog
        fields = (
            "id", "machine_id", "performed_by_id", "performed_at", "summary",
            "cost", "cost_currency", "parts_note", "created_at", "documents",
        )
        read_only_fields = fields


class MaintenanceLogWriteSerializer(MaintenanceCostFields, StrictFieldsSerializer):
    summary = serializers.CharField(max_length=10000)
    performed_at = serializers.DateTimeField(required=False)
    cost = MoneyField(
        max_digits=13, decimal_places=3, min_value=0,
        allow_null=True, required=False,
    )
    parts_note = serializers.CharField(allow_blank=True, default="", required=False, max_length=2000)
    set_idle = serializers.BooleanField(default=False, required=False)
    schedule_id = serializers.IntegerField(min_value=1, required=False, write_only=True)


class MaintenanceDocumentPresignSerializer(StrictFieldsSerializer):
    """Declare size in bytes; PUT-only storage requires it (400 upload_size_required)."""
    size = serializers.IntegerField(required=False, min_value=1)
    filename = serializers.CharField(max_length=255)
    content_type = serializers.CharField(max_length=100, allow_blank=True)


class MaintenanceDocumentUploadSerializer(serializers.Serializer):
    url = serializers.URLField()
    method = serializers.CharField(required=False)
    fields = serializers.DictField(required=False)
    headers = serializers.DictField(required=False)


class MaintenanceDocumentPresignResponseSerializer(serializers.Serializer):
    object_key = serializers.CharField()
    upload = MaintenanceDocumentUploadSerializer()


class MaintenanceDocumentFinalizeSerializer(StrictFieldsSerializer):
    object_key = serializers.CharField(max_length=500)
    original_filename = serializers.CharField(max_length=255, required=False, allow_blank=True)


class MaintenanceDocumentUrlSerializer(serializers.Serializer):
    url = serializers.URLField()


class EmptyActionSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        if data:
            raise serializers.ValidationError(
                {field: gettext("Unexpected field.") for field in sorted(data)}
            )
        return value


class MaintenanceScheduleListSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True, required=False)
    previous = serializers.CharField(allow_null=True, required=False)
    results = MaintenanceScheduleSerializer(many=True)


class MaintenanceLogListSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True, required=False)
    previous = serializers.CharField(allow_null=True, required=False)
    results = MaintenanceLogSerializer(many=True)

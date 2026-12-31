"""Strict printer protocol: measurements only; no device-controlled money fields."""
from django.utils.translation import gettext
from decimal import Decimal

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from rest_framework.settings import api_settings

from apps.machines.consumable_usage import awaits_staff_price
from apps.devices.models import PrinterDeviceBinding, PrinterJob, PrinterJobConsumption
from apps.devices.serializers_input import StorableSerializer


class StrictSerializer(StorableSerializer):
    def check_field_names(self, data):
        if not isinstance(data, dict):
            message = gettext("An object is required.")
            if self.parent is None:
                raise serializers.ValidationError({api_settings.NON_FIELD_ERRORS_KEY: [message]})
            raise serializers.ValidationError(message)
        unknown = set(data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError({key: "Unknown field." for key in sorted(unknown)})


class BindingCreateSerializer(StrictSerializer):
    device_id = serializers.UUIDField()
    machine_id = serializers.IntegerField(min_value=1)
    enabled = serializers.BooleanField(default=True)
    auto_apply_terminal = serializers.BooleanField(default=False)


class BindingUpdateSerializer(StrictSerializer):
    enabled = serializers.BooleanField(required=False)
    auto_apply_terminal = serializers.BooleanField(required=False)


class BindingSerializer(serializers.ModelSerializer):
    last_stop_id = serializers.SerializerMethodField(help_text="The machine's newest stop; send it as `after_stop`.")
    last_stop_at = serializers.SerializerMethodField(help_text="A recent stop to point out, else null.")
    last_stop_age_seconds = serializers.SerializerMethodField(help_text="Its age by the server's clock.")
    last_stop_before_yours = serializers.SerializerMethodField(help_text="Your own stop came after that one.")
    tagged_out_since = serializers.SerializerMethodField(help_text="Since when the machine is tagged out, else null.")

    class Meta:
        model = PrinterDeviceBinding
        fields = ["id", "makerspace", "device", "machine", "enabled", "auto_apply_terminal", "created_at", "updated_at",
                  "last_stop_id", "last_stop_at", "last_stop_age_seconds", "last_stop_before_yours",
                  "tagged_out_since"]
        read_only_fields = fields

    @extend_schema_field(serializers.UUIDField(allow_null=True))
    def get_last_stop_id(self, row):
        return self._note(row)["last_stop_id"]

    @extend_schema_field(serializers.DateTimeField(allow_null=True))
    def get_last_stop_at(self, row):
        return self._note(row)["last_stop_at"]

    @extend_schema_field(serializers.IntegerField(allow_null=True))
    def get_last_stop_age_seconds(self, row):
        return self._note(row)["last_stop_age_seconds"]

    @extend_schema_field(serializers.BooleanField())
    def get_last_stop_before_yours(self, row):
        return self._note(row)["last_stop_before_yours"]

    @extend_schema_field(serializers.DateTimeField(allow_null=True))
    def get_tagged_out_since(self, row):
        return self._note(row)["tagged_out_since"]

    def _note(self, row):
        from apps.devices.stop_marks import stop_note
        notes = self.context.setdefault("_stop_notes", {})
        if row.pk not in notes:
            request = self.context.get("request")
            notes[row.pk] = stop_note(getattr(request, "user", None), row.makerspace_id, machine_id=row.machine_id)
        return notes[row.pk]


class JobCreateSerializer(StrictSerializer):
    binding_id = serializers.UUIDField()
    service_request_id = serializers.IntegerField(min_value=1)
    external_job_id = serializers.CharField(max_length=120)
    after_stop = serializers.UUIDField(required=False, allow_null=True, help_text=(
        "The `last_stop_id` of the printer's binding as the screen read it, or null if there was none. The job is then "
        "refused with 409 `machine_stopped` if a newer stop of the machine is stored. Without the field nothing is "
        "checked."))


class ConsumptionSerializer(StrictSerializer):
    machine_consumable_id = serializers.IntegerField(min_value=1)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))


class ResultSerializer(StrictSerializer):
    operation_id = serializers.UUIDField()
    external_job_id = serializers.CharField(max_length=120)
    outcome = serializers.ChoiceField(choices=["completed", "failed"])
    actual_minutes = serializers.IntegerField(min_value=0, max_value=2147483647)
    consumptions = ConsumptionSerializer(many=True, allow_empty=True, max_length=64)
    failure_reason = serializers.CharField(max_length=1000, required=False, default="", allow_blank=True)
    percent_complete = serializers.IntegerField(min_value=0, max_value=100, required=False, allow_null=True, default=None)
    actual_grams = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0, required=False, allow_null=True, default=None)
    actual_quantity = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0, required=False, allow_null=True, default=None)

    def validate(self, attrs):
        if attrs["outcome"] == "failed" and (not attrs["failure_reason"].strip() or attrs["percent_complete"] is None):
            raise serializers.ValidationError(gettext("Failure requires a reason and percent_complete."))
        if attrs["outcome"] == "completed" and (attrs["failure_reason"] or attrs["percent_complete"] is not None):
            raise serializers.ValidationError(gettext("Completed reports cannot contain failure fields."))
        if attrs["actual_grams"] is not None and attrs["actual_quantity"] is not None:
            raise serializers.ValidationError(gettext("Supply actual_grams or actual_quantity, not both."))
        ids = [row["machine_consumable_id"] for row in attrs["consumptions"]]
        if len(ids) != len(set(ids)):
            raise serializers.ValidationError(gettext("Each consumable may appear once."))
        return attrs


class TelemetrySerializer(StrictSerializer):
    external_job_id = serializers.CharField(max_length=120)
    telemetry_state = serializers.ChoiceField(choices=["idle", "running", "paused"])
    progress_percent = serializers.IntegerField(min_value=0, max_value=100)


class JobConsumptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = PrinterJobConsumption
        fields = ["machine_consumable", "machine_consumable_id_snapshot", "quantity"]


class ApplySerializer(StrictSerializer):
    waive_material = serializers.BooleanField(required=False, default=False,
                                              help_text="Apply without charging the member's reported material.")


def review_reason(job) -> str:
    """Why a held report waits for staff; empty when nothing more than a look is asked."""
    if job.state != "needs_review" or job.outcome != "completed" or job.service_request_id is None:
        return ""
    return "material_unconfirmed" if awaits_staff_price(job.service_request) else ""


class JobSerializer(serializers.ModelSerializer):
    consumptions = JobConsumptionSerializer(many=True, read_only=True)
    review_reason = serializers.SerializerMethodField()

    def get_review_reason(self, obj) -> str:
        return review_reason(obj)

    class Meta:
        model = PrinterJob
        fields = ["id", "command", "makerspace", "device", "machine", "service_request",
                  "machine_name", "service_request_name", "external_job_id", "state",
                  "telemetry_state", "progress_percent", "telemetry_at", "terminal_operation_id",
                  "outcome", "actual_minutes", "failure_reason", "percent_complete", "actual_grams",
                  "actual_quantity", "reported_at", "applied_at", "processed_by", "created_at", "consumptions", "review_reason"]
        read_only_fields = fields

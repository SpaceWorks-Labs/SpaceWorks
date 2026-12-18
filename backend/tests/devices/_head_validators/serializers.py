"""The signed request serializers at HEAD, with model choices frozen as values."""
from decimal import Decimal
import math
import re

from django.utils.translation import gettext
from rest_framework import serializers

# 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/serializers_printers.py
class StrictSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        if not isinstance(data, dict):
            raise serializers.ValidationError(gettext("An object is required."))
        unknown = set(data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError({key: "Unknown field." for key in sorted(unknown)})
        return super().to_internal_value(data)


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


# 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/serializers_commands.py
class AckSerializer(StrictSerializer):
    lease_token = serializers.CharField(min_length=32, max_length=128)


# 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/serializers_labels.py
RESULT_MESSAGES = {
    "ok": "Labels printed.", "out_of_labels": "Printer needs labels.",
    "paper_empty": "Printer needs paper.", "offline": "Printer is unavailable.",
    "printer_error": "Printer reported an error.", "unknown_error": "Printing failed.",
}


class LabelResultSerializer(StrictSerializer):
    operation_id = serializers.UUIDField()
    outcome = serializers.ChoiceField(choices=["succeeded", "retryable_failed", "failed"])
    result_code = serializers.ChoiceField(choices=tuple(RESULT_MESSAGES))

    def validate(self, attrs):
        if (attrs["outcome"] == "succeeded") != (attrs["result_code"] == "ok"):
            raise serializers.ValidationError(gettext("Result code does not match outcome."))
        return attrs


# 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/protocol.py
INTEGRATION_SCHEMA_VERSION = 1


# 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/models_integrations.py (PrinterStatusSnapshot.State)
SNAPSHOT_STATES = ("idle", "preparing", "printing", "paused", "finished", "failed", "error")


# 4b226822e5048d69fdc67d2657a2924a8a1f4575:backend/apps/devices/serializers_integrations.py
MAX_SPOOLS = 16


_TOKEN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def clamp(value, low, high, *, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise serializers.ValidationError(gettext('{label} must be a finite number.').format(label=label))
    return min(max(value, low), high)


class ClampedNumber(serializers.Field):
    def __init__(self, low, high, *, integer=False, **kwargs):
        self.low, self.high, self.integer = low, high, integer
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        value = clamp(data, self.low, self.high, label=self.field_name)
        return int(round(value)) if self.integer else round(float(value), 1)

    def to_representation(self, value):
        return value


class TemperaturesSerializer(StrictSerializer):
    nozzle = ClampedNumber(-40, 400, required=False, allow_null=True)
    bed = ClampedNumber(-40, 200, required=False, allow_null=True)
    chamber = ClampedNumber(-40, 120, required=False, allow_null=True)


class SpoolSerializer(StrictSerializer):
    slot = serializers.IntegerField(min_value=0, max_value=63)
    material = serializers.CharField(max_length=24, allow_blank=True, required=False, default="")
    colour = serializers.CharField(max_length=16, allow_blank=True, required=False, default="")
    remaining_percent = ClampedNumber(0, 100, integer=True, required=False, allow_null=True, default=None)


class StatusSnapshotSerializer(StrictSerializer):
    schema_version = serializers.ChoiceField(choices=[INTEGRATION_SCHEMA_VERSION])
    observed_at = serializers.IntegerField(min_value=1, max_value=4102444800,
                                           help_text="Unix seconds when the printer state was read.")
    state = serializers.ChoiceField(choices=SNAPSHOT_STATES)
    progress_percent = ClampedNumber(0, 100, integer=True, required=False, allow_null=True, default=None)
    layer_current = ClampedNumber(0, 100000, integer=True, required=False, allow_null=True, default=None)
    layer_total = ClampedNumber(0, 100000, integer=True, required=False, allow_null=True, default=None)
    temperatures = TemperaturesSerializer(required=False)
    spools = SpoolSerializer(many=True, required=False, max_length=MAX_SPOOLS)
    clear_token = serializers.CharField(max_length=64, required=False, allow_blank=True, default="")

    def validate_clear_token(self, value):
        if value and not _TOKEN.match(value):
            raise serializers.ValidationError(gettext("Use 1-64 letters, digits, '-' or '_'."))
        return value

    def validate_spools(self, value):
        slots = [row["slot"] for row in value]
        if len(slots) != len(set(slots)):
            raise serializers.ValidationError(gettext("Each spool slot may appear once."))
        return value


class HeartbeatSerializer(StrictSerializer):
    status_snapshot = StatusSnapshotSerializer(required=False)


class JobReportSerializer(StrictSerializer):
    """`started` names the run; `completed`/`failed` carry the existing terminal report."""

    event = serializers.ChoiceField(choices=["started", "completed", "failed"])
    external_job_id = serializers.CharField(max_length=120)
    operation_id = serializers.UUIDField(required=False)
    actual_minutes = serializers.IntegerField(min_value=0, max_value=2147483647, required=False)
    consumptions = ConsumptionSerializer(many=True, allow_empty=True, required=False, max_length=64)
    failure_reason = serializers.CharField(max_length=1000, required=False, allow_blank=True)
    percent_complete = serializers.IntegerField(min_value=0, max_value=100, required=False, allow_null=True)
    actual_grams = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0, required=False, allow_null=True)
    actual_quantity = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0, required=False,
                                               allow_null=True)

    def validate(self, attrs):
        terminal = {key for key in attrs if key not in {"event", "external_job_id"}}
        if attrs["event"] == "started" and terminal:
            raise serializers.ValidationError(gettext("A started report carries only event and external_job_id."))
        if attrs["event"] != "started" and not {"operation_id", "actual_minutes", "consumptions"} <= terminal:
            raise serializers.ValidationError(gettext("A terminal report needs operation_id, actual_minutes and consumptions."))
        return attrs

    def result_payload(self):
        """The existing terminal-report body (``ResultSerializer``) this report maps to."""
        data = dict(self.initial_data)
        event = data.pop("event")
        return {**data, "outcome": event}

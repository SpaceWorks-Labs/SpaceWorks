"""Bounded operational recovery DTOs; no payload, QR or channel credentials."""

from django.utils.translation import gettext
from datetime import timedelta

from django.conf import settings
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.accounts import rbac
from apps.hardware_requests.replay_serializers import hide_private_failure
from apps.hardware_requests.models_replay import ReplayCommand
from apps.hardware_requests.replay_recovery_policy import OPERATION_ACTIONS, subject_context
from apps.hardware_requests.replay_recovery_meanwhile import recorded_meanwhile
from apps.hardware_requests.replay_recovery_subject import subject_summary
from apps.makerspaces.colleague_names import staff_name


class ReplaySubjectSummarySerializer(serializers.Serializer):
    borrower = serializers.CharField(allow_null=True)
    items = serializers.ListField(child=serializers.CharField())


class ReplayMeanwhileReturnSerializer(serializers.Serializer):
    recorded_at = serializers.DateTimeField()
    quantity = serializers.IntegerField(allow_null=True)
    recorded_by = serializers.CharField()


class ReplayRecoverySerializer(serializers.ModelSerializer):
    makerspace_id = serializers.IntegerField(read_only=True)
    station_id = serializers.IntegerField(read_only=True)
    station_name = serializers.CharField(source="station.name")
    station_kind = serializers.CharField(source="station.kind")
    operator_display = serializers.SerializerMethodField()
    predecessor_id = serializers.UUIDField(allow_null=True)
    predecessor_state = serializers.CharField(source="predecessor.state", default=None, allow_null=True)
    evidence_id = serializers.IntegerField(allow_null=True)
    can_view_evidence = serializers.SerializerMethodField()
    subject_request_id = serializers.IntegerField(allow_null=True)
    subject_loan_id = serializers.IntegerField(allow_null=True)
    recovery_request_id = serializers.SerializerMethodField()
    recovery_loan_id = serializers.SerializerMethodField()
    result_request_id = serializers.IntegerField(allow_null=True)
    result_loan_id = serializers.IntegerField(allow_null=True)
    result_return_event_id = serializers.IntegerField(allow_null=True)
    replacement_command_id = serializers.UUIDField(allow_null=True)
    resolved_by_display = serializers.SerializerMethodField()
    retained_until = serializers.SerializerMethodField()
    subject_summary = serializers.SerializerMethodField()
    recorded_meanwhile = serializers.SerializerMethodField()

    class Meta:
        model = ReplayCommand
        fields = ("id", "makerspace_id", "station_id", "station_name", "station_kind", "operator_display",
                  "operation_kind", "operation_version", "aggregate_id", "sequence", "state",
                  "created_at", "client_created_at", "completed_at", "expires_at", "retained_until",
                  "failure_code", "failure_detail", "subject_request_id", "subject_loan_id",
                  "recovery_request_id", "recovery_loan_id", "result_request_id", "result_loan_id",
                  "result_return_event_id", "predecessor_id", "predecessor_state", "evidence_id",
                  "can_view_evidence", "resolution_code", "resolved_at", "resolved_by_display",
                  "replacement_command_id", "subject_summary", "recorded_meanwhile")

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        viewer = getattr(request, "user", None)
        hide_private_failure(data, viewer, instance.makerspace_id,
                             lambda: getattr(instance.subject_request, "requester_id", None))
        return data

    def _staff(self, obj, user):
        name = (user.display_name or user.username)[:150] if user else ""
        return staff_name(self.context, obj.makerspace_id, OPERATION_ACTIONS.values(), user, name)

    def get_operator_display(self, obj) -> str:
        return self._staff(obj, obj.actor)

    def get_resolved_by_display(self, obj) -> str | None:
        return self._staff(obj, obj.resolved_by) or None

    def get_can_view_evidence(self, obj) -> bool:
        return rbac.can(self.context["request"].user, rbac.Action.UPLOAD_EVIDENCE, obj.makerspace_id)

    def get_recovery_request_id(self, obj) -> int | None:
        return subject_context(obj)[0]

    def get_recovery_loan_id(self, obj) -> int | None:
        return subject_context(obj)[1]

    @extend_schema_field(ReplaySubjectSummarySerializer(allow_null=True))
    def get_subject_summary(self, obj):
        return subject_summary(obj, self.context["request"].user)

    @extend_schema_field(ReplayMeanwhileReturnSerializer(many=True))
    def get_recorded_meanwhile(self, obj):
        return recorded_meanwhile(obj, self.context, self._staff)

    def get_retained_until(self, obj) -> str:
        return (obj.completed_at + timedelta(seconds=settings.KIOSK_REPLAY_RETENTION_SECONDS)).isoformat()


class ReplayResolutionSerializer(serializers.Serializer):
    resolution_code = serializers.ChoiceField(choices=ReplayCommand.Resolution.choices)
    replacement_command_id = serializers.UUIDField(required=False, allow_null=True, default=None)

    def validate(self, attrs):
        requires_replacement = attrs["resolution_code"] == ReplayCommand.Resolution.REPLACED_ONLINE
        if requires_replacement != (attrs["replacement_command_id"] is not None):
            raise serializers.ValidationError(gettext("Only replaced_online requires a replacement command UUID."))
        return attrs


class ReplayRecoveryFilterSerializer(serializers.Serializer):
    state = serializers.ChoiceField(choices=["failed"], default="failed")
    resolution = serializers.ChoiceField(choices=["unresolved", "resolved", "all"], default="unresolved")

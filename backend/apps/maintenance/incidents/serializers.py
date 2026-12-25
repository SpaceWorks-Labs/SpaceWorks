"""Serializers for the incident register (staff and the member's own reports)."""

from datetime import timedelta

from django.utils import timezone
from django.utils.translation import gettext
from rest_framework import serializers

from apps.accounts import rbac
from apps.accounts.pii_presentation import PiiMaskingSerializerMixin
from apps.audit.areas import READER_ACTIONS
from apps.makerspaces.colleague_names import Colleagues

from .models import Incident, IncidentAction


#: What opens the register (`scope.is_staff_reader`).
READERS = (rbac.Action.MANAGE_MAKERSPACE, *READER_ACTIONS)


def _name(user):
    return (getattr(user, "display_name", "") or user.get_full_name() or user.username) if user else ""


class IncidentActionSerializer(PiiMaskingSerializerMixin, serializers.ModelSerializer):
    pii_account_fields = ("assignee_name",)

    assignee_name = serializers.SerializerMethodField()

    class Meta:
        model = IncidentAction
        fields = ["id", "description", "assignee", "assignee_name", "due_date", "done_at", "created_at"]
        read_only_fields = fields

    def get_pii_makerspace_id(self, instance):
        return instance.incident.makerspace_id

    def get_assignee_name(self, obj) -> str:
        return _name(obj.assignee)


class IncidentSerializer(PiiMaskingSerializerMixin, serializers.ModelSerializer):
    """The staff reading: every field, with the follow-up actions."""

    pii_account_fields = ("reporter_name", "involved_name", "involved_note")

    reporter_name = serializers.SerializerMethodField()
    involved_name = serializers.SerializerMethodField()
    actions = IncidentActionSerializer(many=True, read_only=True)

    class Meta:
        model = Incident
        fields = ["id", "makerspace", "kind", "severity", "status", "area", "title", "description", "location",
                  "occurred_at", "reporter", "reporter_name", "involved_user", "involved_name", "involved_note",
                  "sponsor_user", "machine", "room", "event", "loan", "booking", "repair_issue", "guest_pass",
                  "triaged_by", "resolution_note", "closed_at", "created_at", "updated_at", "actions"]
        read_only_fields = fields

    def to_representation(self, obj):
        data, request = super().to_representation(obj), self.context.get("request")
        if request is not None and (obj.reporter_id or obj.triaged_by_id):
            known = self.context.setdefault("_colleagues", {})
            if obj.makerspace_id not in known:
                known[obj.makerspace_id] = Colleagues(request.user, obj.makerspace_id, READERS, members_named=True)
            known = known[obj.makerspace_id]
            # Decision 2344: staff of another unit, unless a follow-up is theirs.
            named = {action["assignee"] for action in data["actions"]}
            if not known.knows(obj.reporter_id) and obj.reporter_id not in named:
                data.update(reporter=None, reporter_name=gettext("A colleague"))
            if not known.knows_staff(obj.triaged_by_id) and obj.triaged_by_id not in named:
                data["triaged_by"] = None
        return data

    def get_reporter_name(self, obj) -> str:
        return _name(obj.reporter)

    def get_involved_name(self, obj) -> str:
        return _name(obj.involved_user) or obj.involved_note


class IncidentPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True)
    previous = serializers.CharField(allow_null=True)
    results = IncidentSerializer(many=True)


class MemberIncidentSerializer(serializers.ModelSerializer):
    """What a reporter sees of their own report: no triage notes, assignees or sponsor."""

    class Meta:
        model = Incident
        fields = ["id", "kind", "severity", "status", "area", "title", "description", "location", "occurred_at",
                  "machine", "room", "event", "loan", "booking", "created_at"]
        read_only_fields = fields


class MemberIncidentPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True)
    previous = serializers.CharField(allow_null=True)
    results = MemberIncidentSerializer(many=True)


class _LinkFields(serializers.Serializer):
    machine_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)
    room_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)
    event_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)
    loan_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)
    booking_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)


class MemberIncidentReportSerializer(_LinkFields):
    kind = serializers.ChoiceField(choices=Incident.Kind.choices, default=Incident.Kind.INCIDENT)
    severity = serializers.ChoiceField(choices=Incident.Severity.choices, default=Incident.Severity.LOW)
    title = serializers.CharField(max_length=200)
    description = serializers.CharField(required=False, allow_blank=True, default="", max_length=5000)
    location = serializers.CharField(required=False, allow_blank=True, default="", max_length=200)
    occurred_at = serializers.DateTimeField(
        required=False, help_text="At most five minutes in the future (400 occurred_at_in_future).")

    def validate(self, attrs):
        occurred_at = attrs.get("occurred_at")
        if occurred_at is not None and occurred_at > timezone.now() + timedelta(minutes=5):
            raise serializers.ValidationError({
                "code": "occurred_at_in_future",
                "occurred_at": gettext("The incident time cannot be more than five minutes in the future."),
            })
        return attrs


class StaffIncidentCreateSerializer(MemberIncidentReportSerializer):
    area = serializers.ChoiceField(choices=Incident.Area.choices, required=False)
    involved_user_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)
    involved_note = serializers.CharField(required=False, allow_blank=True, max_length=200)
    sponsor_user_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)
    repair_issue_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)
    guest_pass_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)


class StaffIncidentUpdateSerializer(StaffIncidentCreateSerializer):
    status = serializers.ChoiceField(choices=Incident.Status.choices, required=False)
    resolution_note = serializers.CharField(required=False, allow_blank=True, max_length=5000)
    # Used with partial=True: only the fields sent change.


class IncidentActionCreateSerializer(serializers.Serializer):
    description = serializers.CharField(max_length=300)
    assignee_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)
    due_date = serializers.DateField(required=False, allow_null=True)


class IncidentActionUpdateSerializer(serializers.Serializer):
    done = serializers.BooleanField()

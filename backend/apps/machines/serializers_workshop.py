"""Serializers for induction events and supervised workshop sessions (decision 223)."""

from django.utils.translation import gettext
from rest_framework import serializers

from apps.accounts.rbac import Action
from apps.makerspaces.colleague_names import on_page

from .models import EventInductionLink, SupervisedParticipant, SupervisedSession, SupervisedUse


def _name(user):
    return (getattr(user, "display_name", "") or user.get_full_name() or user.username) if user else ""


def _known(context, space_id):
    """An instructor may be a member, who stays named (963); staff of another unit are not (decision 2375)."""
    return on_page(context, space_id, (Action.MANAGE_MACHINES,), members_named=True)


class InductionLinkCreateSerializer(serializers.Serializer):
    certification_type_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)


class InductionLinkSerializer(serializers.ModelSerializer):
    certification_type_name = serializers.CharField(source="certification_type.name", read_only=True)
    machine_type_id = serializers.IntegerField(source="certification_type.machine_type_id", read_only=True)

    class Meta:
        model = EventInductionLink
        fields = ["id", "event", "certification_type", "certification_type_name", "machine_type_id", "created_at"]
        read_only_fields = fields


class InductionAttendeeSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    name = serializers.CharField()
    is_member = serializers.BooleanField()
    certified_type_ids = serializers.ListField(child=serializers.IntegerField())


class InductionOverviewSerializer(serializers.Serializer):
    links = InductionLinkSerializer(many=True)
    attendees = InductionAttendeeSerializer(many=True)
    can_grant = serializers.BooleanField()


class InductionGrantSerializer(serializers.Serializer):
    user_ids = serializers.ListField(child=serializers.IntegerField(min_value=1, max_value=9223372036854775807), allow_empty=False, max_length=500)
    certification_type_ids = serializers.ListField(child=serializers.IntegerField(min_value=1, max_value=9223372036854775807), required=False, allow_empty=False, max_length=1000)
    expires_at = serializers.DateTimeField(required=False, allow_null=True)


class InductionGrantResultSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    certification_type_id = serializers.IntegerField()
    status = serializers.ChoiceField(choices=["granted", "already_certified", "refused"])
    grant_id = serializers.IntegerField(required=False, allow_null=True)
    guest = serializers.BooleanField(required=False)
    code = serializers.CharField(required=False)


class InductionGrantResponseSerializer(serializers.Serializer):
    results = InductionGrantResultSerializer(many=True)


class GuestGrantRevokeSerializer(serializers.Serializer):
    notes = serializers.CharField(required=False, allow_blank=True, default="", max_length=2000)


class SupervisedSessionOpenSerializer(serializers.Serializer):
    event_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)
    note = serializers.CharField(required=False, allow_blank=True, max_length=300, default="")


class SupervisedSuperviseeSerializer(serializers.Serializer):
    user_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)


class SupervisedUseStartSerializer(serializers.Serializer):
    user_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)
    note = serializers.CharField(required=False, allow_blank=True, max_length=300, default="")


class SupervisedActionSerializer(serializers.Serializer):
    """Close and end take no fields; naming the serializer keeps strays refused, not ignored."""


class SupervisedParticipantSerializer(serializers.ModelSerializer):
    name = serializers.SerializerMethodField()

    class Meta:
        model = SupervisedParticipant
        fields = ["user", "name", "added_at", "removed_at"]
        read_only_fields = fields

    def get_name(self, obj) -> str:
        return _name(obj.user)


class SupervisedUseSerializer(serializers.ModelSerializer):
    instructor = serializers.IntegerField(source="instructor_id", read_only=True, allow_null=True,
                                          help_text="Null when the reader may not know this member of staff.")

    class Meta:
        model = SupervisedUse
        fields = ["id", "user", "instructor", "started_at", "ended_at", "note"]
        read_only_fields = fields

    def to_representation(self, obj):
        data = super().to_representation(obj)
        if not _known(self.context, obj.session.makerspace_id).knows(obj.instructor_id):
            data["instructor"] = None  # the account id tells as much as the name (decision 2375)
        return data


class SupervisedSessionSerializer(serializers.ModelSerializer):
    machine_name = serializers.CharField(source="machine.name", read_only=True)
    instructor = serializers.IntegerField(source="instructor_id", read_only=True, allow_null=True,
                                          help_text="Null when the reader may not know this member of staff.")
    instructor_name = serializers.SerializerMethodField()
    participants = SupervisedParticipantSerializer(many=True, read_only=True)
    uses = SupervisedUseSerializer(many=True, read_only=True)
    is_open = serializers.BooleanField(read_only=True)

    class Meta:
        model = SupervisedSession
        fields = ["id", "makerspace", "machine", "machine_name", "instructor", "instructor_name", "event", "note",
                  "opened_at", "closed_at", "is_open", "participants", "uses"]
        read_only_fields = fields

    def get_instructor_name(self, obj) -> str:
        return _name(obj.instructor)

    def to_representation(self, obj):
        data = super().to_representation(obj)
        if not _known(self.context, obj.makerspace_id).knows(obj.instructor_id):
            data.update(instructor=None, instructor_name=gettext("A colleague"))
        return data


class SupervisedSessionPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True)
    previous = serializers.CharField(allow_null=True)
    results = SupervisedSessionSerializer(many=True)

"""Serializers of the staff machine-access routes (`views_machine_access`, decision 319)."""
from django.utils.translation import gettext
from rest_framework import serializers

from apps.accounts.rbac import Action
from apps.machines.models import MachineAccessGrant
from apps.makerspaces.colleague_names import staff_name


def _name(user):
    return (user.display_name or user.get_full_name() or user.username) if user else ""


def grant_status(row, now=None):
    if row.revoked_at is not None:
        return "revoked"
    return "live" if row.is_live(now) else "expired"


class MachineAccessGrantSerializer(serializers.ModelSerializer):
    member_name = serializers.SerializerMethodField()
    machine_name = serializers.CharField(source="machine.name", default=None, read_only=True)
    machine_type_name = serializers.CharField(source="machine_type.name", default=None, read_only=True)
    granted_by_name = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()
    can_revoke = serializers.SerializerMethodField(
        help_text="Whether the caller may revoke this grant. False for a type-wide grant shown on one machine's "
                  "list to someone without scope over the type (persona-fx-machines F15).")

    class Meta:
        model = MachineAccessGrant
        fields = ["id", "member", "member_name", "machine", "machine_name", "machine_type", "machine_type_name",
                  "granted_by_name", "granted_at", "expires_at", "note", "source", "revoked_at", "status", "can_revoke"]

    def get_can_revoke(self, obj) -> bool:
        reach = self.context.get("revocable")
        if reach is None:
            return True  # a caller that already proved authority (grant results)
        machine_ids, type_ids = reach
        return obj.machine_id in machine_ids or obj.machine_type_id in type_ids

    def get_member_name(self, obj) -> str:
        return _name(obj.member)

    def get_granted_by_name(self, obj) -> str:
        return staff_name(self.context, obj.makerspace_id, (Action.MANAGE_MACHINES,), obj.granted_by,
                          _name(obj.granted_by))

    def get_status(self, obj) -> str:
        return grant_status(obj)


class MachineAccessGrantPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True)
    previous = serializers.CharField(allow_null=True)
    results = MachineAccessGrantSerializer(many=True)


class MachineAccessCreateSerializer(serializers.Serializer):
    member_ids = serializers.ListField(child=serializers.IntegerField(min_value=1, max_value=9223372036854775807), max_length=200, required=False, default=list)
    # The member register selects memberships, not accounts: either id list works (same space only).
    membership_ids = serializers.ListField(child=serializers.IntegerField(min_value=1, max_value=9223372036854775807), max_length=200, required=False, default=list)
    machine_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)
    machine_type_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)
    expires_at = serializers.DateTimeField(required=False, allow_null=True)
    note = serializers.CharField(required=False, allow_blank=True, max_length=1000, default="")

    def validate(self, attrs):
        if not attrs["member_ids"] and not attrs["membership_ids"]:
            raise serializers.ValidationError({"member_ids": gettext("Choose at least one member.")})
        return attrs


class MachineAccessGrantFailureSerializer(serializers.Serializer):
    member_id = serializers.IntegerField()
    membership_id = serializers.IntegerField(required=False, help_text="Present only for an admitted member.")
    detail = serializers.CharField()


class MachineAccessCreateResultSerializer(serializers.Serializer):
    granted = MachineAccessGrantSerializer(many=True)
    failed = MachineAccessGrantFailureSerializer(many=True)


class OpenAccessSerializer(serializers.Serializer):
    open_to_all_members = serializers.BooleanField()


class MachineAccessRevokeSerializer(serializers.Serializer):
    """Decision 2137 (persona-fx-machines F4): a revocation says why; the reason is audited."""
    reason = serializers.CharField(max_length=500)

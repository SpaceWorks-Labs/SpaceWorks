"""Account departure request and response contracts."""

from rest_framework import serializers


class AccountDeletionBlockerSerializer(serializers.Serializer):
    code = serializers.CharField()
    makerspace_id = serializers.IntegerField(allow_null=True)
    makerspace_slug = serializers.CharField(allow_null=True)
    makerspace_name = serializers.CharField(allow_null=True)
    makerspace_member_url = serializers.CharField(allow_null=True)
    organization_url = serializers.CharField(allow_null=True)
    organization_id = serializers.IntegerField(allow_null=True)
    count = serializers.IntegerField(min_value=1)
    detail = serializers.CharField()
    makerspace_closed = serializers.BooleanField(
        help_text="The space is archived, moved away or never opened: only the platform operator can end this.")
    makerspace_paused = serializers.BooleanField(
        help_text="The operator paused the space: it shows its members nothing, so link nowhere, not even for charges.")


class AccountDeletionReauthSerializer(serializers.Serializer):
    required = serializers.BooleanField()
    methods = serializers.ListField(child=serializers.CharField())


class AccountDeletionGuestRecordsSerializer(serializers.Serializer):
    """Records made without signing in, with the address this account has confirmed."""

    donations = serializers.IntegerField(min_value=0)
    pledges = serializers.IntegerField(min_value=0)
    shop_orders = serializers.IntegerField(min_value=0)
    issue_reports = serializers.IntegerField(min_value=0)
    registrations = serializers.IntegerField(min_value=0)
    ticket_places = serializers.IntegerField(min_value=0)
    bookings = serializers.IntegerField(min_value=0)
    machine_jobs = serializers.IntegerField(min_value=0)
    hardware_requests = serializers.IntegerField(min_value=0)


class AccountDeletionPreviewSerializer(serializers.Serializer):
    deletable = serializers.BooleanField()
    restorable = serializers.BooleanField()
    restore_reason = serializers.CharField()
    blockers = AccountDeletionBlockerSerializer(many=True)
    guest_records = AccountDeletionGuestRecordsSerializer()
    reauth = AccountDeletionReauthSerializer()


class AccountDeletionRequestSerializer(serializers.Serializer):
    confirm = serializers.ChoiceField(choices=["DELETE"])


class AccountDeletionResultSerializer(serializers.Serializer):
    deleted_at = serializers.DateTimeField()
    purge_after = serializers.DateTimeField()


class AccountDeletionRefusedSerializer(serializers.Serializer):
    blockers = AccountDeletionBlockerSerializer(many=True)

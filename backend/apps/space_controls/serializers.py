"""Response and request shapes of the space-control API (documented in OpenAPI)."""

from rest_framework import serializers

from apps.managed_hosting.serializers import CurrencyLimitUsageSerializer

STATES = ("active", "read_only", "suspended", "archived", "scheduled", "importing", "aborted")


class SpaceHealthUsageRowSerializer(serializers.Serializer):
    amounts = CurrencyLimitUsageSerializer(many=True, required=False, allow_null=True)
    key = serializers.CharField()
    label = serializers.CharField()
    used = serializers.IntegerField(allow_null=True)
    limit = serializers.IntegerField(allow_null=True)
    unit = serializers.CharField(help_text="`bytes`, `count` or `amount` (labelled currency partitions).")
    percent = serializers.FloatField(allow_null=True)


class SpaceHealthUsageSerializer(serializers.Serializer):
    managed = serializers.BooleanField()
    resources = SpaceHealthUsageRowSerializer(many=True)


class SpaceSuspensionSerializer(serializers.Serializer):
    at = serializers.DateTimeField()
    reason = serializers.CharField()
    by = serializers.CharField(allow_null=True)


class SpaceReadOnlyStateSerializer(SpaceSuspensionSerializer):
    source = serializers.ChoiceField(choices=("manual", "trial_expired", "payment_overdue"))


class SpaceScheduleStateSerializer(serializers.Serializer):
    archive_on = serializers.DateTimeField(allow_null=True)
    purge_due_at = serializers.DateTimeField(allow_null=True)
    purge_grace_days = serializers.IntegerField()
    note = serializers.CharField(allow_blank=True)
    scheduled_by = serializers.CharField(allow_null=True)
    scheduled_at = serializers.DateTimeField(allow_null=True)
    last_schedule_error_at = serializers.DateTimeField(allow_null=True)
    reminders_sent = serializers.ListField(child=serializers.CharField())
    waiting_for = serializers.ListField(child=serializers.CharField(),
                                        help_text="Why a due purge waits, as sentences; empty when nothing holds it.")


class SpaceHealthDrillSerializer(serializers.Serializer):
    outcome = serializers.ChoiceField(choices=("passed", "failed"))
    finished_at = serializers.DateTimeField(allow_null=True)


class SpaceCopiesOutOfReachSerializer(serializers.Serializer):
    destination_name = serializers.CharField()
    copies = serializers.IntegerField()


class SpaceHealthBackupsSerializer(serializers.Serializer):
    last_backed_up_at = serializers.DateTimeField(allow_null=True)
    last_drill = SpaceHealthDrillSerializer(allow_null=True)
    copies_out_of_reach = SpaceCopiesOutOfReachSerializer(
        many=True, help_text="Copies at a retired destination. The app cannot delete them; a purge leaves them there.")


class SpaceHealthSecuritySerializer(serializers.Serializer):
    blocked_accounts = serializers.IntegerField()
    locked_settings = serializers.IntegerField()


class SpaceHealthManagerSerializer(serializers.Serializer):
    membership_id = serializers.IntegerField()
    user_id = serializers.IntegerField()
    name = serializers.CharField(allow_null=True)
    email = serializers.CharField(allow_blank=True)


class SpaceHealthPlanSerializer(serializers.Serializer):
    key = serializers.CharField()
    name = serializers.CharField()
    trial_ends_at = serializers.DateTimeField(allow_null=True)


class SpaceHealthProblemSerializer(serializers.Serializer):
    key = serializers.CharField()
    status = serializers.ChoiceField(choices=("ok", "warn", "error"))
    message = serializers.CharField()
    fix_url = serializers.CharField(allow_blank=True, allow_null=True)


class SpaceUnsettledMoneySerializer(serializers.Serializer):
    pending_payments = serializers.DictField(child=serializers.CharField())
    open_event_payouts_minor = serializers.DictField(child=serializers.IntegerField())


class SpaceImportPurgeSerializer(serializers.Serializer):
    unsettled = SpaceUnsettledMoneySerializer()
    people_recorded = serializers.BooleanField(help_text="False: the import has no record of its people, so they stay.")


class SpaceMovedOutSerializer(serializers.Serializer):
    server = serializers.CharField(help_text="The number of the server the space moved to.")
    fingerprint = serializers.CharField()
    moved_at = serializers.DateTimeField()


class HealthCardSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    slug = serializers.CharField()
    public_code = serializers.CharField()
    state = serializers.ChoiceField(choices=STATES)
    lifecycle_state = serializers.CharField()
    created_at = serializers.DateTimeField()
    archived_at = serializers.DateTimeField(allow_null=True)
    suspended = SpaceSuspensionSerializer(allow_null=True)
    read_only = SpaceReadOnlyStateSerializer(allow_null=True)
    schedule = SpaceScheduleStateSerializer(allow_null=True)
    usage = SpaceHealthUsageSerializer()
    usage_peak_percent = serializers.FloatField(allow_null=True)
    last_activity_at = serializers.DateTimeField(allow_null=True)
    backups = SpaceHealthBackupsSerializer()
    security = SpaceHealthSecuritySerializer()
    open_issues = serializers.IntegerField()
    modules = serializers.ListField(child=serializers.CharField())
    managers = SpaceHealthManagerSerializer(many=True)
    import_purge = SpaceImportPurgeSerializer(
        allow_null=True, help_text="Only for an aborted import: what a purge of this copy takes with it.")
    moved_out = SpaceMovedOutSerializer(
        allow_null=True, help_text="Set while the space counts as moved to another server. Ask whether it runs there before a purge.")
    hosting_type = serializers.ChoiceField(choices=["own", "hosted"], help_text="Decision 236: the stored type.")
    hosted = serializers.BooleanField(help_text="Limits, plans and hosting billing apply now (hosted and hosting on).")
    plan = SpaceHealthPlanSerializer(
        allow_null=True, required=False,
        help_text="Present only while MANAGED_PLANS_ENABLED is on (the managed-hosting limiter, #187A).")

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if "plan" not in instance:
            data.pop("plan", None)
        return data


class HealthCardDetailSerializer(HealthCardSerializer):
    problems = SpaceHealthProblemSerializer(many=True)


class SpaceControlReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(min_length=10, max_length=500)


class SpaceControlEmptySerializer(serializers.Serializer):
    pass


CONFIRM_MOVED = ("Needed for a space that moved to another server: it is switched on there, or nobody needs it any more. "
                 "Without it the answer is 409 `space_moved_unconfirmed`.")


class SpaceScheduleRequestSerializer(serializers.Serializer):
    archive_on = serializers.DateTimeField(required=False, allow_null=True, default=None)
    purge_grace_days = serializers.IntegerField(min_value=1, max_value=3650, default=90)
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")
    confirm_slug = serializers.CharField(max_length=50)
    confirm_moved = serializers.BooleanField(default=False, help_text=CONFIRM_MOVED)


class SpacePurgeRequestSerializer(serializers.Serializer):
    confirm_slug = serializers.CharField(max_length=50)
    confirm_moved = serializers.BooleanField(default=False, help_text=CONFIRM_MOVED)
    confirm_hosting_money = serializers.BooleanField(default=False, help_text=(
        "The platform still owes this space an extra hosting payment and you settle it outside the app. Without "
        "it the answer is 409 `purge_refused_hosting_money`."))


class SpaceTransferRequestSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    previous_membership_id = serializers.IntegerField(required=False, allow_null=True, default=None, min_value=1, max_value=9223372036854775807)
    previous_outcome = serializers.ChoiceField(choices=("keep_staff", "revoke", "keep_manager"), default="keep_staff")
    previous_roles = serializers.ListField(child=serializers.CharField(max_length=80), required=False, default=list, max_length=50)


class SpaceTransferResultSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=("transferred", "invited"))
    card = HealthCardSerializer()
    invitation_email_status = serializers.CharField(required=False, allow_null=True)

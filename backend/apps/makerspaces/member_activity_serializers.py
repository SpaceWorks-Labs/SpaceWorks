from rest_framework import serializers

from apps.machines.service_queue_eta_serializers import ServiceRequestEtaSerializer

class MemberLoanActivitySerializer(serializers.Serializer):
    request_id = serializers.IntegerField()
    renewal_count = serializers.IntegerField()
    can_renew = serializers.BooleanField()
    renewal_refusal = serializers.CharField(allow_null=True)
    label = serializers.CharField()
    checked_out_at = serializers.DateTimeField()
    due_at = serializers.DateTimeField(allow_null=True)
    overdue = serializers.BooleanField()


class MemberPrintActivitySerializer(serializers.Serializer):
    # Private to the owner: the id and can_cancel drive the dashboard's Cancel control.
    request_id = serializers.IntegerField()
    can_cancel = serializers.BooleanField()
    public_token = serializers.UUIDField()
    status = serializers.CharField()
    title = serializers.CharField()
    created_at = serializers.DateTimeField()
    accepted_at = serializers.DateTimeField(allow_null=True)
    started_at = serializers.DateTimeField(allow_null=True)
    completed_at = serializers.DateTimeField(allow_null=True)
    cancelled_at = serializers.DateTimeField(allow_null=True)
    estimated_minutes = serializers.IntegerField()
    queue_position = serializers.IntegerField(allow_null=True)
    queue_approved_ahead = serializers.IntegerField(allow_null=True)
    queue_awaiting_review_ahead = serializers.IntegerField(allow_null=True)
    eta = ServiceRequestEtaSerializer(allow_null=True)


class MemberEventRegistrationActivitySerializer(serializers.Serializer):
    registration_id = serializers.IntegerField()
    checkin_token = serializers.UUIDField(allow_null=True)
    event_title = serializers.CharField()
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()
    timezone_name = serializers.CharField(help_text="The event's own clock, on which its times are shown.")
    status = serializers.CharField()
    cancellation_cutoff_at = serializers.DateTimeField()
    can_cancel = serializers.BooleanField()
    waitlist_position = serializers.IntegerField(allow_null=True)
    feedback_available = serializers.BooleanField()
    feedback_path = serializers.CharField(allow_null=True)
    certificate = serializers.DictField(allow_null=True)


class MemberMachineServiceActivitySerializer(serializers.Serializer):
    request_id = serializers.IntegerField()
    can_cancel = serializers.BooleanField()
    public_token = serializers.UUIDField()
    machine_type = serializers.CharField(required=False)
    machine_type_name = serializers.CharField()
    title = serializers.CharField()
    status = serializers.CharField()
    created_at = serializers.DateTimeField()
    cancelled_at = serializers.DateTimeField(allow_null=True)
    queue_position = serializers.IntegerField(allow_null=True)
    queue_approved_ahead = serializers.IntegerField(allow_null=True)
    queue_awaiting_review_ahead = serializers.IntegerField(allow_null=True)
    eta = ServiceRequestEtaSerializer(allow_null=True)


class MemberPresenceActivitySerializer(serializers.Serializer):
    started_at = serializers.DateTimeField()
    expires_at = serializers.DateTimeField()
    ended_at = serializers.DateTimeField(allow_null=True)
    end_reason = serializers.CharField(allow_blank=True)
    active = serializers.BooleanField()


class MemberAccountabilitySerializer(serializers.Serializer):
    membership_active = serializers.BooleanField()
    waiver_acceptance_required = serializers.BooleanField()
    restriction_code = serializers.CharField(allow_null=True)


class MemberLoanHistorySerializer(serializers.Serializer):
    label = serializers.CharField()
    checked_out_at = serializers.DateTimeField()
    returned_at = serializers.DateTimeField(allow_null=True)
    due_at = serializers.DateTimeField(allow_null=True)
    returned_late = serializers.BooleanField()


class MemberRequestHistorySerializer(serializers.Serializer):
    id = serializers.IntegerField()  # the member's own request: lets them withdraw it (L12)
    status = serializers.CharField()
    created_at = serializers.DateTimeField()
    item_count = serializers.IntegerField()
    returned_quantity = serializers.IntegerField()
    damaged_quantity = serializers.IntegerField()
    missing_quantity = serializers.IntegerField()


class MemberDuesSerializer(serializers.Serializer):
    dues_amount = serializers.CharField()
    dues_currency = serializers.CharField(help_text=(
        "The currency the dues charge uses: the space's payment-settings default currency."))
    # Amounts are strings keyed by currency code, never one summed number: outstanding
    # money cannot be added across currencies. Null when the ledger could not be read --
    # distinct from an empty map, which means nothing is outstanding.
    outstanding_by_currency = serializers.DictField(
        child=serializers.CharField(), allow_null=True
    )


class MemberTermSerializer(serializers.Serializer):
    plan_name = serializers.CharField()
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()
    current = serializers.BooleanField()
    # True only when no term is current AND the space has switched on
    # `lapsed_members_cannot_borrow` -- the member's own explanation for a refusal.
    blocks_borrowing = serializers.BooleanField()
    price = serializers.CharField(required=False, allow_null=True)
    currency = serializers.CharField(required=False)


class MemberIncludedHoursSerializer(serializers.Serializer):
    """One pool of the member's current term: plan hours per term, used and left (minutes)."""

    kind = serializers.ChoiceField(choices=["booking", "machine"])
    term_id = serializers.IntegerField()
    plan_name = serializers.CharField()
    term_starts_at = serializers.DateTimeField()
    term_ends_at = serializers.DateTimeField()
    allowance_minutes = serializers.IntegerField()
    used_minutes = serializers.IntegerField()
    remaining_minutes = serializers.IntegerField()


class MemberNoticeSerializer(serializers.Serializer):
    """A fact about the reader, derived from their own rows.

    Not `notifications.Notification`: that table is makerspace-wide, has no recipient
    and shares one `read_at`, so serving it would leak staff alerts.
    """

    level = serializers.CharField()
    event = serializers.CharField(help_text="Notice key, including renewal_credit_review_pending for a held cancellation.")
    title = serializers.CharField()
    body = serializers.CharField(allow_blank=True)


class MemberEventRolesSerializer(serializers.Serializer):
    application_review_stages = serializers.IntegerField()
    speaker_slots = serializers.IntegerField()


class MemberActivitySerializer(serializers.Serializer):
    active_hardware_loans = MemberLoanActivitySerializer(many=True)
    print_requests = MemberPrintActivitySerializer(many=True, required=False)
    machine_service_requests = MemberMachineServiceActivitySerializer(many=True, required=False)
    bookings = serializers.DictField(child=serializers.ListField(), required=False)
    event_registrations = MemberEventRegistrationActivitySerializer(many=True, required=False)
    # Present with the events module on: the caller's own review-panel / speaker rows in this space.
    event_roles = MemberEventRolesSerializer(required=False)
    recent_presence_sessions = MemberPresenceActivitySerializer(many=True)
    currently_checked_in = serializers.BooleanField()
    accountability = MemberAccountabilitySerializer()
    loan_history = MemberLoanHistorySerializer(many=True, required=False)
    request_history = MemberRequestHistorySerializer(many=True, required=False)
    membership_dues = MemberDuesSerializer(required=False)
    # The member's current (else latest) plan term; null when they have never held one.
    membership_term = MemberTermSerializer(required=False, allow_null=True)
    # Decision 221(d): present only with bookings on; empty when the plan includes no hours.
    included_hours = MemberIncludedHoursSerializer(many=True, required=False)
    notices = MemberNoticeSerializer(many=True, required=False)

"""Admission boundary and read schemas shared by staff and applicant routes."""
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from apps.payments.money_fields import MoneyField

from apps.forms_schema.serializers import CustomFormSchemaField
from apps.makerspaces.membership_admission_forms import answers_for
from apps.makerspaces.membership_admission_settings import RECIPES
from apps.makerspaces.models import MakerspaceMembershipSettings, MembershipPlan, MembershipRequest, MembershipVouch
from apps.core.input_bounds import MaxItemsValidator


class AdmissionSettingsSerializer(serializers.ModelSerializer):
    recipe = serializers.ChoiceField(choices=tuple(RECIPES), required=False, write_only=True)
    application_schema = CustomFormSchemaField(required=False, allow_null=True, schema_context="application")
    default_plan = serializers.PrimaryKeyRelatedField(queryset=MembershipPlan.objects.none(), required=False, allow_null=True)
    vouches_required = serializers.IntegerField(min_value=1, max_value=5, required=False)
    voucher_pending_limit = serializers.IntegerField(min_value=1, max_value=100, required=False)
    voucher_min_tenure_days = serializers.IntegerField(min_value=0, max_value=3650, required=False)
    vouch_expiry_days = serializers.IntegerField(min_value=1, max_value=365, required=False)
    request_expiry_days = serializers.IntegerField(min_value=1, max_value=365, required=False)
    joining_fee_currency = serializers.RegexField(r"^[A-Za-z]{3}$", required=False)
    # Release 2 (L4): rejoin days, member-number pattern (X12) and the consent ledger (X10).
    rejoin_after_days = serializers.IntegerField(min_value=1, max_value=3650, required=False, allow_null=True)
    consent_purposes = serializers.JSONField(required=False, validators=[MaxItemsValidator(50)])
    # Decision 975: when the form is asked, and the typed auto-approval conditions (validated by the service).
    form_due_days = serializers.IntegerField(min_value=1, max_value=90, required=False)
    auto_approval_conditions = serializers.JSONField(
        required=False, validators=[MaxItemsValidator(12)],
        help_text="Allow-listed conditions [{type, ...}]: form_complete, verified_email, verified_phone, age_range "
                  "{min,max}, smart_group {smart_group_id}, payment_received, invite_code, unit {unit_id}.")

    class Meta:
        model = MakerspaceMembershipSettings
        fields = ("configured", "join_mode", "vouches_required", "voucher_min_tenure_days", "voucher_pending_limit",
                  "vouch_expiry_days", "vouch_replaces_approval", "payment_timing", "application_schema",
                  "default_plan", "joining_fee", "joining_fee_currency", "rejoin_dues_rule", "request_expiry_days", "recipe",
                  "rejoin_after_days", "member_number_pattern", "privacy_notice_version", "consent_purposes",
                  "join_order", "form_due_days", "auto_approve", "auto_approval_conditions")
        read_only_fields = ("configured",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        space = self.context.get("makerspace")
        if space:
            self.fields["default_plan"].queryset = MembershipPlan.objects.filter(makerspace=space, is_active=True)

    def validate_joining_fee_currency(self, value):
        return value.lower()

    def validate_member_number_pattern(self, value):
        from apps.makerspaces.membership_number import validate_pattern
        return validate_pattern(value)

    def validate_consent_purposes(self, value):
        from apps.makerspaces.membership_consent import validate_purposes
        return validate_purposes(value)


class PublicAdmissionSerializer(serializers.Serializer):
    join_mode = serializers.CharField()
    vouches_required = serializers.IntegerField()
    application_schema = serializers.JSONField(allow_null=True)
    default_plan = serializers.DictField(allow_null=True)
    joining_fee = MoneyField(max_digits=13, decimal_places=3)
    joining_fee_currency = serializers.CharField()
    payment_timing = serializers.CharField()
    join_order = serializers.CharField(required=False)
    invite_only = serializers.BooleanField(required=False, help_text="True when only people holding an invite link may apply: show 'Invite only', no apply action.")
    accepts_applications = serializers.BooleanField(required=False, help_text="False for invite-only and closed spaces: the join page offers no apply action.")
    vouching = serializers.BooleanField(required=False, help_text="True when the space or one of its plans joins by member vouches: offer members the vouch form.")
    join_fields = serializers.DictField(child=serializers.CharField(), required=False)
    groupings = serializers.ListField(
        child=serializers.DictField(), required=False,
        help_text="Decision 960: dimensions the join form asks, each {id, name, kind, required, values:[{id, name, parent_id}]}. Send the answers as `grouping_values`.")


class VouchSerializer(serializers.ModelSerializer):
    voucher_id = serializers.IntegerField()
    voucher_name = serializers.CharField(source="voucher.display_name")

    class Meta:
        model = MembershipVouch
        fields = ("voucher_id", "voucher_name", "created_at", "expires_at")


class AdmissionPaymentSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    status = serializers.CharField()
    amount = MoneyField(max_digits=13, decimal_places=3)
    currency = serializers.CharField()
    online_payment_available = serializers.SerializerMethodField()

    def get_online_payment_available(self, payment) -> bool:
        from apps.payments.availability import online_payments_enabled_for
        return payment.status == "pending" and online_payments_enabled_for(payment)


class AdmissionRequestSerializer(serializers.ModelSerializer):
    application_answers = serializers.SerializerMethodField()
    vouches = VouchSerializer(many=True)
    admission_payment = AdmissionPaymentSerializer(allow_null=True)

    class Meta:
        model = MembershipRequest
        fields = ("id", "state", "vouch_code", "application_answers", "vouches", "admission_payment", "expires_at",
                  "changes_note", "changes_requested_at", "changes_rounds", "edit_schema", "join_fields",
                  "form_due_at", "form_completed_at", "hold_note", "hold_until", "payment_lapsed", "refund_from",
                  "pay_by", "space_closed", "time_zone",
                  "bank_payment_pending", "payment_being_checked")

    # Parity O-F2: what the applicant edits while a request is sent back for changes -- the form the
    # application was made with (staff-only questions removed, as on the join page) and the plan's
    # join-form extras. Null in every other state, so nothing new is exposed outside the edit window.
    edit_schema = serializers.SerializerMethodField()
    join_fields = serializers.SerializerMethodField()
    # Decision 2298: a charge that can no longer be paid, and money that is to come back (from whom).
    payment_lapsed = serializers.SerializerMethodField()
    refund_from = serializers.SerializerMethodField()
    pay_by = serializers.SerializerMethodField()
    space_closed = serializers.SerializerMethodField()
    bank_payment_pending = serializers.SerializerMethodField()

    def get_bank_payment_pending(self, obj) -> bool:
        from apps.payments import debits
        payment = obj.admission_payment if obj.admission_payment_id else None
        return obj.state == "awaiting_payment" and payment is not None and debits.pending(payment)

    time_zone = serializers.CharField(source="makerspace.timezone", read_only=True)
    payment_being_checked = serializers.SerializerMethodField()

    def get_payment_being_checked(self, obj) -> bool:
        from apps.payments.checkout_coordination import settlement_in_progress
        payment = obj.admission_payment if obj.admission_payment_id else None
        return obj.state == "awaiting_payment" and payment is not None and settlement_in_progress(payment)

    @extend_schema_field(serializers.DateTimeField(allow_null=True))
    def get_pay_by(self, obj):
        from apps.makerspaces.membership_plan_promise import pay_by
        end = pay_by(obj)
        return serializers.DateTimeField().to_representation(end) if end else None

    def get_space_closed(self, obj) -> bool:
        from apps.makerspaces.membership_plan_promise import space_closed
        return obj.state == "awaiting_payment" and space_closed(obj.makerspace)

    def get_payment_lapsed(self, obj) -> bool:
        from apps.makerspaces.membership_plan_promise import lapsed_admissions
        return (obj.state == "awaiting_payment" and obj.admission_payment_id is not None
                and lapsed_admissions(obj.makerspace_id).filter(pk=obj.pk).exists())

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_refund_from(self, obj):
        from apps.payments.constants import PAID_PAYMENT_STATUSES
        payment = obj.admission_payment if obj.admission_payment_id else None
        # A late capture leaves a cancelled charge cancelled; its refund case says money came in.
        paid = payment is not None and (payment.status in PAID_PAYMENT_STATUSES
                                        or payment.refund_cases.exclude(status="declined").exists())
        return obj.makerspace.name if paid and obj.state in ("canceled", "expired", "revoked") else None

    @extend_schema_field(serializers.JSONField(allow_null=True))
    def get_application_answers(self, obj):
        return answers_for(obj)

    @extend_schema_field(serializers.JSONField(allow_null=True))
    def get_edit_schema(self, obj):
        if obj.state != MembershipRequest.State.CHANGES_REQUESTED:
            return None
        from apps.makerspaces.membership_plan_policy import public_schema
        return public_schema(obj.application_schema)

    @extend_schema_field(serializers.DictField(child=serializers.CharField(), allow_null=True))
    def get_join_fields(self, obj):
        if obj.state != MembershipRequest.State.CHANGES_REQUESTED:
            return None
        from apps.makerspaces.membership_join_fields import modes
        return modes(obj.makerspace, obj.selected_plan)


class AdmissionExportSerializer(serializers.Serializer):
    requests = AdmissionRequestSerializer(many=True)


class AdmissionVouchInputSerializer(serializers.Serializer):
    confirm = serializers.BooleanField(required=False)


class AdmissionVouchOutcomeSerializer(serializers.ModelSerializer):
    """A voucher receives the outcome, never the applicant's private submission."""
    class Meta:
        model = MembershipRequest
        fields = ("id", "state")


class AdmissionAnswersSerializer(serializers.Serializer):
    application_answers = serializers.JSONField(required=False, allow_null=True, validators=[MaxItemsValidator(200)])

"""Serializers for the staff membership-plan, term and invitation-request surfaces."""
from django.utils.translation import gettext
import re

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from apps.accounts.concealed_fields import ConcealedPrimaryKeyRelatedField
from apps.core.input_bounds import MaxItemsValidator
from apps.payments.money import exponent_ok
from apps.payments.money_fields import CurrencyAmountsMixin, MoneyField

from apps.admin_api.serializers_membership_plan_rules import validate_plan_rules
from apps.forms_schema.serializers import CustomFormSchemaField
from apps.groupings.models import SmartGroup
from apps.makerspaces.models import InvitationRequest, MembershipPlan, MembershipTerm
from apps.makerspaces.membership_renewal_credit import may_resolve_review, review_candidates

_CURRENCY = re.compile(r"^[A-Za-z]{3}$")


class MembershipPlanSerializer(CurrencyAmountsMixin, serializers.ModelSerializer):
    currency_amounts = ("amount", "renewal_amount", "renewal_price", "joining_fee")
    application_schema = CustomFormSchemaField(required=False, allow_null=True, schema_context="application")
    renewal_price = MoneyField(max_digits=13, decimal_places=3, read_only=True)
    unpaid_admissions = serializers.SerializerMethodField(
        help_text="Approved applicants of this closed plan who have not paid yet; 0 while it is open.")
    cancel_unpaid_admissions = serializers.BooleanField(
        write_only=True, required=False,
        help_text="On an update that leaves the plan closed: cancel those charges and tell each applicant.")

    def get_unpaid_admissions(self, plan) -> int:
        from apps.makerspaces.membership_plan_promise import unpaid_admissions
        return unpaid_admissions(plan).count()

    def create(self, validated_data):
        validated_data.pop("cancel_unpaid_admissions", None)  # a new plan has no applicants
        return super().create(validated_data)

    class Meta:
        model = MembershipPlan
        fields = [
            "id", "name", "interval", "custom_days", "amount", "currency", "is_active",
            "created_at", "updated_at", "loan_max_active", "loan_max_items",
            "auto_renew", "renewal_open_days", "renewal_grace_days", "renewal_retries",
            "reminder_days_before", "reminder_days_after",
            # Release 2 (G16, X5, X6, X8, X9): type, prices, per-plan overrides, listing.
            "plan_type", "fixed_end_date", "renewal_amount", "renewal_price", "joining_fee",
            "rejoin_rule", "rejoin_after_days", "payment_timing", "join_mode", "join_order", "application_schema",
            "late_renewal", "slug", "description", "sort_order", "is_public", "archived_at",
            # Decision 221(d): hours each term includes before the hourly booking price.
            "included_booking_hours", "included_machine_hours",
            # Parity O-B3 (`billing.plan_sac`): the plan's own SAC code; blank = the space-wide one.
            "sac_code",
            # Parity O-B2: what the join form collects (`membership.join_photo`, `membership.join_contact_fields`).
            "join_photo", "join_phone", "join_state",
            # FEAT-RENEWAL: payment mode + hand-payment instructions, renewal conditions.
            "payment_mode", "payment_instructions", "renewal_requires_approval", "renewal_reask_answers",
            "renewal_reask_photo", "renewal_extra_grace_days", "renew_into", "renewal_smart_group",
            "unpaid_admissions", "cancel_unpaid_admissions",
        ]
        # `makerspace` comes from the URL, never the body: accepting it would let a
        # manager in one space price memberships in another.
        read_only_fields = ["id", "created_at", "updated_at", "archived_at"]
        extra_kwargs = {"description": {"max_length": 5000},
                        "reminder_days_before": {"validators": [MaxItemsValidator(10)]},
                        "reminder_days_after": {"validators": [MaxItemsValidator(10)]}}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Fail closed: with no makerspace known nothing is selectable. A foreign or missing group answers the
        # same 404 (decision 733/1088), not a field-keyed 400; an archived one is still refused in validation.
        space = self.context.get("makerspace")
        space_id = getattr(space, "pk", None) or getattr(self.instance, "makerspace_id", None)
        queryset = SmartGroup.objects.none() if space_id is None else SmartGroup.objects.filter(makerspace_id=space_id)
        self.fields["renewal_smart_group"] = ConcealedPrimaryKeyRelatedField(
            queryset=queryset, required=False, allow_null=True)

    def amounts_currency(self, plan):
        return plan.currency

    def validate_sac_code(self, value):
        from apps.makerspaces.platform import feature_enabled
        from apps.payments.tax.plan_sac import validate_plan_sac

        try:
            value = validate_plan_sac(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))
        space = self.context.get("makerspace")
        # Clearing the code is always allowed; setting one needs the switch (and so the GST policy behind it).
        if value and space is not None and not feature_enabled(space, "billing.plan_sac"):
            raise serializers.ValidationError(gettext("Turn on the per-plan SAC code setting first."))
        return value

    def validate_currency(self, value):
        if not _CURRENCY.match(value or ""):
            raise serializers.ValidationError(gettext("Use a three-letter ISO 4217 code."))
        return value.lower()

    def validate(self, attrs):
        for name in ("reminder_days_before", "reminder_days_after"):
            values = attrs.get(name, [])
            if not isinstance(values, list) or len(values) > 10 or any(
                type(day) is not int or not 1 <= day <= 365 for day in values
            ):
                raise serializers.ValidationError({name: gettext("Use up to ten day offsets between 1 and 365.")})
        interval = attrs.get("interval", getattr(self.instance, "interval", None))
        custom_days = attrs.get("custom_days", getattr(self.instance, "custom_days", None))
        if interval == MembershipPlan.Interval.CUSTOM_DAYS:
            if not custom_days:
                raise serializers.ValidationError(
                    {"custom_days": gettext("Required for a custom-days interval.")}
                )
        elif custom_days is not None:
            # Silently normalising would hide a client bug; refusing keeps the row honest.
            raise serializers.ValidationError(
                {"custom_days": gettext("Only a custom-days interval takes a day count.")}
            )
        attrs = validate_plan_rules(attrs, self.instance, self.context.get("makerspace"))
        current_currency = getattr(self.instance, "currency", "usd")
        currency = attrs.get("currency", current_currency)
        for field in ("amount", "renewal_amount", "joining_fee"):
            if field not in attrs and currency == current_currency:
                continue
            amount = attrs.get(field, getattr(self.instance, field, None))
            if currency == current_currency and self.instance is not None and amount == getattr(self.instance, field, None):
                continue  # sent back as it is stored, from before this rule
            if amount is not None and not exponent_ok(amount, currency):
                raise serializers.ValidationError(
                    {"detail": gettext("This amount has more decimals than the currency allows."), "field": field},
                    code="invalid_amount_precision",
                )
        return attrs


class RenewalCreditCandidateSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    amount = MoneyField()
    currency = serializers.CharField(allow_blank=True)
    applied_at = serializers.DateTimeField()


class RenewalCreditReviewSerializer(serializers.Serializer):
    requested_at = serializers.DateTimeField()
    candidates = RenewalCreditCandidateSerializer(many=True)
    can_resolve = serializers.BooleanField()


class ResolveRenewalCreditReviewSerializer(serializers.Serializer):
    credit_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1, max_value=9223372036854775807),
        help_text="The verified credits for this renewal. An empty list confirms that no credit is due.",
    )
    currency = serializers.RegexField(_CURRENCY, required=False, help_text="Required when restoring credits.")

    def validate(self, attrs):
        ids = attrs["credit_ids"]
        if len(ids) != len(set(ids)):
            raise serializers.ValidationError({"credit_ids": gettext("Select each credit only once.")})
        currency = attrs.get("currency", "").lower()
        if ids and not currency:
            raise serializers.ValidationError({"currency": gettext("Enter the currency used for the renewal.")})
        attrs["currency"] = currency if ids else ""
        return attrs


class MembershipTermCancelSerializer(serializers.Serializer):
    credit_review = ResolveRenewalCreditReviewSerializer(required=False)


class MembershipTermSerializer(serializers.ModelSerializer):
    plan_name = serializers.CharField(source="plan.name", read_only=True)
    standing = serializers.SerializerMethodField()
    is_lifetime = serializers.BooleanField(read_only=True)
    renewal_credit_review = serializers.SerializerMethodField()

    class Meta:
        model = MembershipTerm
        fields = [
            "id", "membership", "plan", "plan_name", "starts_at", "ends_at", "status",
            "renewal_payment", "created_by", "created_at",
            # Frozen at opening (X6) and the derived standing (X7).
            "kind", "price", "joining_fee", "currency", "plan_type", "standing", "is_lifetime",
            "renewal_credit_review",
        ]
        read_only_fields = fields

    def get_standing(self, obj) -> str:
        from django.utils import timezone

        from apps.makerspaces.membership_term_history import standing
        return standing(obj, timezone.now())

    @extend_schema_field(RenewalCreditReviewSerializer(allow_null=True))
    def get_renewal_credit_review(self, obj):
        if not obj.renewal_credit_review_at:
            return None
        request = self.context.get("request")
        return RenewalCreditReviewSerializer({
            "requested_at": obj.renewal_credit_review_at,
            "candidates": review_candidates(obj),
            "can_resolve": request is not None and may_resolve_review(request.user, obj.membership.makerspace_id),
        }).data


class MembershipTermCreateSerializer(serializers.Serializer):
    plan_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)
    starts_at = serializers.DateTimeField(required=False, allow_null=True)


class InvitationRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = InvitationRequest
        fields = [
            "id", "name", "email", "phone", "message", "status", "handled_by",
            "handled_at", "created_at",
        ]
        read_only_fields = fields

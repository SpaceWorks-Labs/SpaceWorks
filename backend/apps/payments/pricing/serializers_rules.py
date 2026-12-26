"""API shapes for item overrides, discount rules, loan fee waivers and damage/lost charges."""

from django.utils.translation import gettext
from rest_framework import serializers
from apps.payments.money_fields import MoneyField

from apps.accounts import rbac
from apps.accounts.concealed_fields import ConcealedPrimaryKeyRelatedField
from apps.accounts.pii_presentation import PiiMaskingSerializerMixin
from apps.payments.models_pricing import PriceOverride, PricingDomain
from apps.payments.models_pricing_rules import LoanFeeWaiver, PriceDiscount


class PriceOverrideComponentSerializer(serializers.Serializer):
    component = serializers.CharField()
    label = serializers.CharField()
    unit = serializers.CharField()
    has_cap = serializers.BooleanField()
    mode = serializers.ChoiceField(choices=PriceOverride.Mode.choices)
    amount = MoneyField(max_digits=13, decimal_places=3, allow_null=True)
    cap = MoneyField(max_digits=13, decimal_places=3, allow_null=True)
    effective_amount = MoneyField(max_digits=13, decimal_places=3)
    effective_source = serializers.CharField()
    default_amount = MoneyField(max_digits=13, decimal_places=3)


class PriceOverrideCardSerializer(serializers.Serializer):
    target_type = serializers.ChoiceField(choices=PriceOverride.TargetType.choices)
    target_id = serializers.IntegerField()
    label = serializers.CharField()
    domain = serializers.CharField()
    currency = serializers.CharField()
    editable = serializers.BooleanField()
    enabled = serializers.BooleanField()
    components = PriceOverrideComponentSerializer(many=True)


class PriceOverrideWriteSerializer(serializers.Serializer):
    component = serializers.CharField(max_length=32)
    mode = serializers.ChoiceField(choices=PriceOverride.Mode.choices)
    amount = MoneyField(max_digits=13, decimal_places=3, min_value=0, required=False, allow_null=True)
    cap = MoneyField(max_digits=13, decimal_places=3, min_value=0, required=False, allow_null=True)

    def validate(self, attrs):
        if attrs["mode"] == PriceOverride.Mode.CUSTOM and attrs.get("amount") is None:
            raise serializers.ValidationError({"amount": gettext("Enter the custom price.")})
        return attrs


class PriceDiscountSerializer(PiiMaskingSerializerMixin, serializers.ModelSerializer):
    # A member-specific rule names an account: masked for a superadmin without a window.
    pii_account_fields = ("member_name",)
    plan_name = serializers.CharField(source="plan.name", read_only=True, allow_null=True, default=None)
    member_name = serializers.SerializerMethodField()
    domains = serializers.ListField(child=serializers.ChoiceField(choices=PricingDomain.choices), required=False, max_length=20)
    components = serializers.ListField(child=serializers.CharField(max_length=32), required=False, max_length=20)

    class Meta:
        model = PriceDiscount
        fields = ("id", "name", "audience", "plan", "plan_name", "member", "member_name", "domains", "components",
                  "percent_bps", "amount_off", "starts_at", "ends_at", "is_active", "archived_at", "created_at",
                  "updated_at")
        read_only_fields = ("id", "archived_at", "created_at", "updated_at")

    def get_fields(self):
        """Plans and members are chosen from this space only (no cross-space id probing)."""
        fields = super().get_fields()
        space = self.context.get("makerspace")
        from apps.accounts.models import User
        from apps.makerspaces.models import MembershipPlan
        if space is None:  # no space in context: nothing resolves (fail closed)
            fields["plan"].queryset = MembershipPlan.objects.none()
            fields["member"].queryset = User.objects.none()
        else:
            # A foreign or missing id answers the same 404 (decision 733/1084), not a field-keyed 400.
            fields["plan"] = ConcealedPrimaryKeyRelatedField(
                queryset=MembershipPlan.objects.filter(makerspace=space), required=False, allow_null=True)
            fields["member"] = ConcealedPrimaryKeyRelatedField(
                queryset=User.objects.filter(
                    makerspace_memberships__makerspace=space, makerspace_memberships__status="active").distinct(),
                required=False, allow_null=True)
        return fields

    def get_member_name(self, rule) -> str | None:
        if not rule.member_id:
            return None
        return rule.member.display_name or rule.member.get_full_name() or rule.member.username

    def validate(self, attrs):
        if attrs.get("percent_bps") is not None and attrs.get("amount_off") is not None:
            raise serializers.ValidationError({"detail": gettext("Choose a percentage or an amount, not both."),
                                               "code": "discount_invalid"})
        return attrs


#: Each of these opens the money of a loan.
LOAN_READERS = (rbac.Action.RETURN_REQUEST, rbac.Action.ISSUE_REQUEST, rbac.Action.VIEW_FINANCE)


class LoanFeeWaiverSerializer(PiiMaskingSerializerMixin, serializers.ModelSerializer):
    pii_account_fields = ("created_by_name",)
    created_by = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True, help_text="Null when the reader, limited to one unit, does not know this colleague.")
    created_by_name = serializers.SerializerMethodField()
    revoked = serializers.SerializerMethodField()
    covered = serializers.SerializerMethodField()

    class Meta:
        model = LoanFeeWaiver
        fields = ("id", "request", "components", "covered", "reason", "revokes", "revoked", "created_by",
                  "created_by_name", "created_at")
        read_only_fields = fields

    def get_created_by_name(self, row) -> str:
        user = row.created_by
        return user.display_name or user.get_full_name() or user.username

    def get_revoked(self, row) -> bool:
        return not row.is_revocation and hasattr(row, "revocation")

    def get_covered(self, row) -> list[str]:
        return sorted(row.covered())

    def to_representation(self, row):
        data = super().to_representation(row)
        if not self._colleagues(row).knows_staff(row.created_by_id):
            data.update(created_by=None, created_by_name=gettext("A colleague"))
        return data

    def _colleagues(self, row):
        """Staff limited to one unit are not told who of another unit waived (decision 2344); asked once per page."""
        from apps.makerspaces.colleague_names import Colleagues
        cache = self.context.setdefault("waiver_colleagues", {})
        if row.makerspace_id not in cache:
            cache[row.makerspace_id] = Colleagues(self.context["request"].user, row.makerspace_id, LOAN_READERS)
        return cache[row.makerspace_id]


class LoanFeeWaiverCreateSerializer(serializers.Serializer):
    components = serializers.ListField(child=serializers.ChoiceField(choices=LoanFeeWaiver.Component.choices),
                                       required=False, allow_empty=True, max_length=10)
    reason = serializers.CharField(max_length=500, allow_blank=True)


class LoanFeeWaiverRevokeSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500, allow_blank=True)


class LoanFeeWaiverResultSerializer(serializers.Serializer):
    waiver = LoanFeeWaiverSerializer()
    waived_payment_ids = serializers.ListField(child=serializers.IntegerField())
    refund_case_ids = serializers.ListField(child=serializers.IntegerField())


class LoanChargeSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    subject_type = serializers.CharField()
    subject_id = serializers.IntegerField()
    label = serializers.CharField()
    amount = MoneyField(max_digits=13, decimal_places=3)
    currency = serializers.CharField()
    status = serializers.CharField()
    created_at = serializers.DateTimeField()


class LoanAccountabilityRowSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    issue_type = serializers.CharField()
    quantity = serializers.IntegerField()
    item_label = serializers.CharField(allow_null=True)
    has_return_photo = serializers.BooleanField()
    suggested_amount = MoneyField(max_digits=13, decimal_places=3)
    suggested_source = serializers.CharField()
    charge = LoanChargeSerializer(allow_null=True)
    no_charge_decided = serializers.BooleanField(help_text="Staff recorded \"no charge\" for this row.")


class LoanChargesSerializer(serializers.Serializer):
    request_id = serializers.IntegerField()
    currency = serializers.CharField()
    pricing_enabled = serializers.BooleanField()
    charges_enabled = serializers.BooleanField(help_text="Loan charges are tracked (charges.enabled + "
                                               "charges.loans). False: the space lends for free and no "
                                               "damage/lost charge can be raised.")
    waivers_enabled = serializers.BooleanField()
    can_waive = serializers.BooleanField()
    borrower_outside_unit = serializers.BooleanField(help_text="The caller is limited to one unit and the borrower "
                                                     "is not in it: every charge or waiver write answers 404.")
    charges = LoanChargeSerializer(many=True)
    waivers = LoanFeeWaiverSerializer(many=True)
    accountability = LoanAccountabilityRowSerializer(many=True)


class LoanAccountabilityChargeSerializer(serializers.Serializer):
    amount = MoneyField(max_digits=13, decimal_places=3, min_value=0)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class LoanAccountabilityChargeResultSerializer(serializers.Serializer):
    charge = LoanChargeSerializer(allow_null=True)
    free_reason = serializers.CharField(allow_null=True)

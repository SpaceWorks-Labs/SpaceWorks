"""Managed-hosting API shapes (#187A)."""

from django.utils.translation import gettext
from django.utils import timezone
from rest_framework import serializers
from apps.core.input_bounds import MaxItemsValidator
from drf_spectacular.utils import extend_schema_field

from .availability import online_billing_enabled
from .models import HostingInvoice, HostingInvoiceReceipt, HostingPlan, PlatformHostingBillingSettings
from .plans import validate_limits, validate_modules


class HostingPlanSerializer(serializers.ModelSerializer):
    space_count = serializers.SerializerMethodField()

    class Meta:
        model = HostingPlan
        fields = ("id", "key", "name", "description", "is_active", "trial_days", "price_minor", "currency",
                  "billing_period", "limits", "allowed_modules", "space_count", "created_at", "updated_at")
        read_only_fields = ("id", "space_count", "created_at", "updated_at")
        # Decision 2322: a new plan must name its price (0 is a free plan); a PATCH that leaves it out keeps it.
        extra_kwargs = {"limits": {"validators": [MaxItemsValidator(100)]},
                        "allowed_modules": {"validators": [MaxItemsValidator(200)]},
                        "price_minor": {"required": True}}

    def get_space_count(self, obj) -> int:
        return obj.assignments.count()

    def validate_limits(self, value):
        return validate_limits(value)

    def validate_allowed_modules(self, value):
        return validate_modules(value)


class OverLimitResourceSerializer(serializers.Serializer):
    key = serializers.CharField()
    label = serializers.CharField()
    used = serializers.IntegerField()
    limit = serializers.IntegerField()


class OverLimitSpaceSerializer(serializers.Serializer):
    makerspace_id = serializers.IntegerField()
    name = serializers.CharField()
    resources = OverLimitResourceSerializer(many=True)
    disallowed_modules = serializers.ListField(child=serializers.CharField())


class HostingPlanPatchResultSerializer(HostingPlanSerializer):
    over_limit = OverLimitSpaceSerializer(many=True, help_text="Up to 50 affected spaces, ordered by makerspace ID.")
    over_limit_total = serializers.IntegerField(min_value=0, help_text="All affected spaces on the plan; "
                                                "`over_limit` shows the first 50 of them.")
    checked = serializers.IntegerField(min_value=0, help_text="Plan assignments scanned for this summary.")
    dry_run = serializers.BooleanField(help_text="True when this was a preview (`?dry_run=true`): nothing was saved.")

    class Meta(HostingPlanSerializer.Meta):
        fields = (*HostingPlanSerializer.Meta.fields, "over_limit", "over_limit_total", "checked", "dry_run")


class HostingPlanAssignmentSerializer(serializers.Serializer):
    makerspace_id = serializers.IntegerField()
    plan = HostingPlanSerializer()
    assigned_at = serializers.DateTimeField()
    trial_ends_at = serializers.DateTimeField(allow_null=True)
    trial_expired = serializers.SerializerMethodField()

    def get_trial_expired(self, obj) -> bool:
        return obj.trial_expired_at is not None


class HostingPlanAssignRequestSerializer(serializers.Serializer):
    plan_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)
    trial_days = serializers.IntegerField(min_value=0, max_value=365, required=False, allow_null=True, default=None)


class HostingInvoiceReceiptSerializer(serializers.ModelSerializer):
    recorded_by = serializers.SerializerMethodField()

    class Meta:
        model = HostingInvoiceReceipt
        fields = ("method", "reference", "received_on", "amount_minor", "recorded_at", "recorded_by", "note")
        read_only_fields = fields

    def get_recorded_by(self, obj) -> str | None:
        return (obj.recorded_by.display_name or obj.recorded_by.username) if obj.recorded_by else None


class HostingExtraPaymentSerializer(serializers.Serializer):
    reference = serializers.CharField(max_length=200)
    method = serializers.CharField(read_only=True)
    amount_minor = serializers.IntegerField(read_only=True, allow_null=True)
    currency = serializers.CharField(read_only=True)
    refunded = serializers.BooleanField(read_only=True)


class HostingExtraRefundSerializer(serializers.Serializer):
    reference = serializers.CharField(max_length=200)


class HostingInvoiceSerializer(serializers.ModelSerializer):
    billing_contact_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), max_length=50, read_only=True,
        help_text="Empty uses current Space Managers; explicit IDs only select current authorized billing contacts.")
    makerspace = serializers.SerializerMethodField()
    overdue = serializers.SerializerMethodField()
    online_payable = serializers.SerializerMethodField()
    receipts = HostingInvoiceReceiptSerializer(many=True, read_only=True)
    page_open = serializers.SerializerMethodField(help_text="A payment page is open; recording by hand closes it.")
    extra_payments = serializers.SerializerMethodField()

    class Meta:
        model = HostingInvoice
        fields = ("id", "number", "makerspace", "makerspace_name", "description", "amount_minor", "currency",
                  "due_on", "billing_contact_ids", "period_start", "period_end", "status", "overdue", "paid_at", "voided_at",
                  "void_reason", "receipts", "online_payable", "created_at", "page_open", "extra_payments")
        read_only_fields = fields

    def get_page_open(self, obj) -> bool:
        from .billing import _has_page

        return obj.status == HostingInvoice.Status.OPEN and _has_page(obj)

    @extend_schema_field(HostingExtraPaymentSerializer(many=True))
    def get_extra_payments(self, obj):
        from .extra_payments import extra_payments_for

        if not hasattr(self, "_extra"):
            self._extra = extra_payments_for(self.parent.instance if self.parent else [obj])
        return self._extra.get(obj.pk, [])

    def get_makerspace(self, obj) -> dict | None:
        return {"id": obj.makerspace_id, "name": obj.makerspace.name} if obj.makerspace_id else None

    def get_overdue(self, obj) -> bool:
        return obj.status == HostingInvoice.Status.OPEN and obj.due_on < timezone.localdate()

    def get_online_payable(self, obj) -> bool:
        if obj.status != HostingInvoice.Status.OPEN or not online_billing_enabled():
            return False
        if not hasattr(self, "_checkout_ready"):  # one read for a whole list
            self._checkout_ready = PlatformHostingBillingSettings.load().checkout_ready()
        return self._checkout_ready


class BillingContactChoiceSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()


class BillingContactsWriteSerializer(serializers.Serializer):
    invoice_id = serializers.IntegerField(min_value=1)
    billing_contact_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), max_length=50)


class SpaceHostingInvoiceSerializer(HostingInvoiceSerializer):
    """The Space Manager's view: who recorded a receipt stays the platform's business."""

    billing_contact_options = serializers.SerializerMethodField()

    class Meta(HostingInvoiceSerializer.Meta):
        fields = (*(name for name in HostingInvoiceSerializer.Meta.fields
                    if name not in ("page_open", "extra_payments")), "billing_contact_options")

    @extend_schema_field(BillingContactChoiceSerializer(many=True))
    def get_billing_contact_options(self, obj):
        from .billing_contacts import choices
        cache = self.context.setdefault("billing_contact_options", {})
        if obj.makerspace_id not in cache:
            cache[obj.makerspace_id] = choices(obj.makerspace_id) if obj.makerspace_id else []
        return cache[obj.makerspace_id]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        for receipt in data["receipts"]:
            receipt.pop("recorded_by", None)
        return data


class HostingInvoiceCreateSerializer(serializers.Serializer):
    billing_contact_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), max_length=50, required=False, default=list)
    makerspace_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)
    amount_minor = serializers.IntegerField(min_value=1, max_value=2147483647)
    currency = serializers.RegexField(r"^[A-Za-z]{3}$")
    description = serializers.CharField(max_length=300)
    due_on = serializers.DateField()
    period_start = serializers.DateField(required=False, allow_null=True, default=None)
    period_end = serializers.DateField(required=False, allow_null=True, default=None)


class HostingInvoicePaymentSerializer(serializers.Serializer):
    method = serializers.ChoiceField(choices=("bank_transfer", "cash", "cheque", "card_offline", "other"))
    reference = serializers.CharField(max_length=200)
    received_on = serializers.DateField()
    note = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
    close_open_page = serializers.BooleanField(required=False, default=False)


class HostingInvoiceVoidSerializer(serializers.Serializer):
    reason = serializers.CharField(min_length=3, max_length=300)


class HostingBillingSettingsSerializer(serializers.ModelSerializer):
    online_billing_switch = serializers.SerializerMethodField()
    provider = serializers.CharField(max_length=16, required=False, allow_blank=True,
                                     help_text="`stripe`, `razorpay`, or blank for none.")
    stripe_secret_key = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=256)
    stripe_webhook_secret = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=256)
    razorpay_key_secret = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=256)
    razorpay_webhook_secret = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=256)

    class Meta:
        model = PlatformHostingBillingSettings
        fields = ("auto_enforce_enabled", "grace_days", "notice_templates", "online_billing_switch", "provider", "razorpay_key_id",
                  *PlatformHostingBillingSettings.SECRET_FIELDS, "updated_at")
        read_only_fields = ("updated_at",)
        extra_kwargs = {"grace_days": {"min_value": 0, "max_value": 365},
                        "notice_templates": {"validators": [MaxItemsValidator(10)]}}

    def validate_provider(self, value):
        if value not in ("", "stripe", "razorpay"):
            raise serializers.ValidationError(gettext("Choose stripe, razorpay or none."))
        return value

    def validate_notice_templates(self, value):
        from .billing_notice_templates import validate
        return validate(value)

    def get_online_billing_switch(self, obj) -> bool:
        return online_billing_enabled()

    def to_representation(self, instance):
        data = super().to_representation(instance)
        configured = data.get("notice_templates", {})
        if configured and not set(configured).issubset({"tenant", "operator"}):
            data["notice_templates"] = {"tenant": configured, "operator": {}}
        for field in PlatformHostingBillingSettings.SECRET_FIELDS:
            data[f"{field}_set"] = bool(getattr(instance, field))
        return data


class HostingCheckoutSerializer(serializers.Serializer):
    url = serializers.URLField()


class CurrencyLimitUsageSerializer(serializers.Serializer):
    """No exchange rates: amounts are exact decimal strings labelled by currency."""
    currency = serializers.RegexField(r"^[A-Z]{3}$")
    used = serializers.RegexField(r"^\d+(?:\.\d+)?$")
    remaining = serializers.RegexField(r"^\d+(?:\.\d+)?$", allow_null=True)
    percent = serializers.FloatField(allow_null=True)


class HostingPlanUsageRowSerializer(serializers.Serializer):
    amounts = CurrencyLimitUsageSerializer(many=True, required=False, allow_null=True)
    key = serializers.CharField()
    label = serializers.CharField()
    used = serializers.IntegerField(allow_null=True)
    limit = serializers.IntegerField(allow_null=True)
    unit = serializers.CharField(help_text="`bytes`, `count` or `amount` (labelled currency partitions).")
    area = serializers.CharField(required=False, help_text="Console area of the key (people, inventory, ... storage).")
    percent = serializers.FloatField(allow_null=True)
    level = serializers.CharField(help_text="`ok`, `warning` (from 80 %) or `limit` (100 %).")
    group = serializers.CharField(required=False, help_text="Module group of the key (decision 328a).")


class PlatformUsageRowSerializer(serializers.Serializer):
    amounts = CurrencyLimitUsageSerializer(many=True, required=False, allow_null=True)
    key = serializers.CharField()
    label = serializers.CharField()
    used = serializers.IntegerField(allow_null=True)
    limit = serializers.IntegerField(allow_null=True, help_text="null = unlimited (the default).")
    unit = serializers.CharField(help_text="`count`, `bytes`, `per_minute` or `amount`; amount usage is in labelled decimal-string partitions.")
    percent = serializers.FloatField(allow_null=True)
    level = serializers.CharField(help_text="`ok`, `warning` (from 80 %) or `limit` (100 %).")
    area = serializers.CharField(required=False, help_text="Console group of the key (people, inventory, ..., storage).")
    group = serializers.CharField(required=False, help_text="Module group of the key (decision 328a).")


class HostingPlanUsageSerializer(serializers.Serializer):
    plan = serializers.DictField(allow_null=True)
    trial_ends_at = serializers.DateTimeField(allow_null=True)
    read_only_reason = serializers.CharField(allow_null=True)
    resources = HostingPlanUsageRowSerializer(many=True)
    groups = serializers.ListField(child=serializers.DictField(), required=False,
                                   help_text="Module groups (key, label) in the order of the module switch screens.")
    warnings = serializers.ListField(child=serializers.CharField())
    hosted = serializers.BooleanField(
        required=False, help_text="Decision 236: false for an own space (no plan, no limits, unlimited).")
    platform_resources = PlatformUsageRowSerializer(
        many=True, required=False,
        help_text="This month's use of the PLATFORM credentials against the superadmin's allowance (every space).")
    space_quota_resources = PlatformUsageRowSerializer(
        many=True, required=False,
        help_text="Superadmin-set quotas on this space (events, bookings, payments and every other resource key); read-only here. "
                  "null limit = none.")
    platform_switches = serializers.DictField(
        child=serializers.BooleanField(), required=False,
        help_text="Per-space choice 'use the platform's credentials when this space has none' for email, sms, "
                  "whatsapp, native_push and wallet (default true). Change with PATCH contract-channel "
                  "(use_platform_sender) or the wallet-credentials route (use_platform_credentials).")

"""Staff shop shapes (release 2 L22): catalogue, stock, orders, desk, cash-up and settings.

Buyer names and emails on an order are scoped PII: a superadmin without an open PII window
sees them masked (`PiiMaskingSerializerMixin`, #114.1).
"""

from django.utils.translation import gettext
from rest_framework import serializers
from apps.core.input_bounds import MaxItemsValidator
from apps.payments.money_fields import MoneyField

from apps.accounts import rbac
from apps.accounts.pii_presentation import PiiMaskingSerializerMixin
from apps.makerspaces.colleague_names import namer

from .models import ShopOrder, ShopProduct, ShopSettings, ShopStockMovement, ShopVariant
from .serializers_public import ShopLineInputSerializer, ShopOrderLineSerializer

from .pickup_status import pickup_event_title, pickup_requires_staff_confirmation

from apps.payments.money import MONEY  # noqa: E402
from .serializers_cash import ShopCashCloseSerializer, ShopCashOpenSerializer, ShopCashSessionSerializer  # noqa: E402,F401


class ShopStaffVariantSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(required=False, min_value=1, max_value=9223372036854775807)
    linked_product_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)
    available = serializers.SerializerMethodField()

    class Meta:
        model = ShopVariant
        fields = ("id", "name", "options", "sku", "price", "on_hand", "held", "reorder_point", "linked_product_id",
                  "is_active", "sort_order", "archived_at", "available")
        read_only_fields = ("on_hand", "held", "archived_at", "available")
        extra_kwargs = {"options": {"validators": [MaxItemsValidator(3)]},
                        "price": {"help_text": "Uses the space currency. Excess precision returns 400 "
                                               "`invalid_amount_precision`."}}

    def get_available(self, variant) -> int:
        from apps.inventory.availability import shop_sellable
        return shop_sellable(variant)


class ShopComponentSerializer(serializers.Serializer):
    variant_id = serializers.IntegerField(min_value=1)
    quantity = serializers.IntegerField(min_value=1, max_value=999, default=1)


class ShopProductSerializer(serializers.ModelSerializer):
    variants = ShopStaffVariantSerializer(many=True, required=False, max_length=500)
    components = serializers.SerializerMethodField()
    component_input = ShopComponentSerializer(many=True, required=False, write_only=True, source="components_in", max_length=200)
    image_url = serializers.SerializerMethodField()
    price = MoneyField(**MONEY, required=False, write_only=True, min_value=0,
                       help_text="Default variant price in the space currency. Excess precision returns 400 "
                                 "`invalid_amount_precision`.")

    class Meta:
        model = ShopProduct
        fields = ("id", "kind", "name", "slug", "description", "image_url", "category", "is_public", "is_active",
                  "sort_order", "unit", "max_per_order", "members_only", "show_exact_stock", "tax_rate_bps",
                  "hsn_code", "bundle_mode", "archived_at", "created_at", "updated_at", "variants", "components",
                  "component_input", "price")
        read_only_fields = ("archived_at", "created_at", "updated_at")
        extra_kwargs = {"slug": {"required": False}}

    def get_components(self, product) -> list[dict]:
        return [{"variant_id": part.component_id, "quantity": part.quantity} for part in product.components.all()]

    def get_image_url(self, product) -> str:
        from apps.inventory import public_image_storage
        return public_image_storage.public_url(product.image_key) or ""


class ShopStockMoveSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=("restock", "count", "damage", "internal_use"))
    quantity = serializers.IntegerField(min_value=-100000, max_value=100000, required=False)
    counted = serializers.IntegerField(
        min_value=0, max_value=100000, required=False,
        help_text="Shelf count only: what is on the shelf now, instead of a signed quantity.")
    reason = serializers.CharField(max_length=200, allow_blank=True, required=False, default="")

    def validate(self, attrs):
        if "counted" in attrs:
            if attrs["kind"] != "count" or "quantity" in attrs:
                raise serializers.ValidationError({"counted": gettext("Only a shelf count takes a counted number.")})
        elif "quantity" not in attrs:
            raise serializers.ValidationError({"quantity": gettext("Enter a quantity.")})
        if attrs["kind"] == "restock" and attrs["quantity"] <= 0:
            raise serializers.ValidationError({"quantity": gettext("A restock adds at least one unit.")})
        if attrs["kind"] != "restock" and not attrs.get("reason", "").strip():
            raise serializers.ValidationError({"reason": gettext("Say why the count changed.")})
        if attrs.get("quantity") == 0:
            raise serializers.ValidationError({"quantity": gettext("Enter a change other than zero.")})
        return attrs


class ShopMovementSerializer(serializers.ModelSerializer):
    actor_name = serializers.SerializerMethodField()

    class Meta:
        model = ShopStockMovement
        fields = ("id", "variant", "kind", "quantity", "balance_after", "reason", "order", "actor_name", "created_at")

    def get_actor_name(self, row) -> str:
        if not row.actor_id:
            return ""
        if "_name_for" not in self.context:
            actor = getattr(self.context.get("request"), "user", None)
            self.context["_name_for"] = namer(actor, row.makerspace_id, rbac.Action.VIEW_SHOP)
        return self.context["_name_for"](row.actor, row.actor.username)


class ShopReturnRowSerializer(serializers.Serializer):
    line_id = serializers.IntegerField(min_value=1)
    quantity = serializers.IntegerField(min_value=1, max_value=999)
    disposition = serializers.ChoiceField(choices=("restock", "write_off"))


class ShopReturnSerializer(serializers.Serializer):
    rows = ShopReturnRowSerializer(many=True, min_length=1, max_length=50)
    reason = serializers.CharField(max_length=200, allow_blank=True, required=False, default="")


class ShopStaffReturnSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    line_id = serializers.IntegerField()
    quantity = serializers.IntegerField()
    disposition = serializers.CharField()
    amount = MoneyField(**MONEY)
    refund_case_id = serializers.IntegerField(allow_null=True)
    created_at = serializers.DateTimeField()


class ShopStaffOrderSerializer(PiiMaskingSerializerMixin, serializers.ModelSerializer):
    lines = ShopOrderLineSerializer(many=True, read_only=True)
    returns = ShopStaffReturnSerializer(many=True, read_only=True)
    buyer_name = serializers.SerializerMethodField()
    buyer_email = serializers.SerializerMethodField()
    payment_status = serializers.SerializerMethodField()
    pickup_event_title = serializers.SerializerMethodField()
    pickup_requires_staff_confirmation = serializers.SerializerMethodField()
    space_timezone = serializers.CharField(source="makerspace.timezone", read_only=True,
                                           help_text="The space's IANA zone: the order's times read on its clock.")
    buyer_outside_unit = serializers.SerializerMethodField(
        help_text="True for staff limited to one unit when the buyer is not of it: the email fields are empty, and no "
                  "cancelling, returning or sending the receipt to a typed address.")
    pii_account_fields = ("buyer_name", "buyer_email")

    class Meta:
        model = ShopOrder
        fields = ("id", "makerspace", "channel", "status", "buyer", "buyer_name", "buyer_email", "guest_name",
                  "guest_email", "pickup_at", "pickup_event", "pickup_event_title", "pickup_code", "currency",
                  "pickup_requires_staff_confirmation",
                  "subtotal", "discount_total", "total", "tax_total", "amount_due", "created_at", "expires_at",
                  "paid_at", "ready_at", "collected_at", "closed_at", "close_reason", "cash_session", "lines",
                  "returns", "payment_status", "buyer_outside_unit", "space_timezone")

    def get_buyer_outside_unit(self, order) -> bool:
        from .unit_scope import buyer_outside_unit
        actor = getattr(self.context.get("request"), "user", None)
        return actor is not None and buyer_outside_unit(actor, order, self.context.setdefault("_unit_people", {}))

    def to_representation(self, order):
        data = super().to_representation(order)
        if data.get("buyer_outside_unit"):  # the handover needs the name and the code, not an address (2342)
            data.update({name: "" for name in ("buyer_email", "guest_email") if name in data})
        return data

    def get_buyer_name(self, order) -> str:
        if order.buyer_id:
            return (order.buyer.get_full_name() or getattr(order.buyer, "display_name", "") or order.buyer.username)
        return order.guest_name

    def get_buyer_email(self, order) -> str:
        return (order.buyer.email or "") if order.buyer_id else order.guest_email

    def get_payment_status(self, order) -> str:
        if hasattr(order, "payment_status_for_list"):
            return order.payment_status_for_list or "none"
        from .orders_core import order_payment
        payment = order_payment(order)
        return payment.status if payment else "none"

    def get_pickup_event_title(self, order) -> str:
        return pickup_event_title(order)

    def get_pickup_requires_staff_confirmation(self, order) -> bool:
        return pickup_requires_staff_confirmation(order)


class ShopStaffOrderPageSerializer(serializers.Serializer):
    """The staff order queue page; `status_counts` holds every status under the other filters."""
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = ShopStaffOrderSerializer(many=True)
    status_counts = serializers.DictField(child=serializers.IntegerField())


class ShopDeskPaymentSerializer(serializers.Serializer):
    method = serializers.ChoiceField(choices=("cash", "upi", "card_machine"), default="cash")
    reference = serializers.CharField(max_length=64, allow_blank=True, required=False, default="")
    received_at = serializers.DateTimeField(required=False, allow_null=True)
    hand_over = serializers.BooleanField(required=False, default=True)


class ShopPosQuoteSerializer(serializers.Serializer):
    lines = ShopLineInputSerializer(many=True, min_length=1, max_length=50)
    member_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)


class ShopPosSaleSerializer(ShopPosQuoteSerializer, ShopDeskPaymentSerializer):
    quote_digest = serializers.CharField(required=False, allow_blank=True, max_length=64)
    receipt_email = serializers.EmailField(required=False, allow_blank=True, max_length=254)


class ShopCollectSerializer(serializers.Serializer):
    pickup_code = serializers.CharField(max_length=12)


class ShopCancelSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=200, allow_blank=True, required=False, default="")


class ShopMemberHitSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()


class ShopSettingsSerializer(serializers.ModelSerializer):
    currency = serializers.SerializerMethodField()

    class Meta:
        model = ShopSettings
        fields = ("online_hold_minutes", "desk_hold_hours", "returns_window_days", "first_reminder_days",
                  "second_reminder_days", "uncollected_cancel_days", "policy_text", "pickup_note", "updated_at",
                  "currency")
        read_only_fields = ("updated_at",)

    def get_currency(self, settings) -> str:
        from apps.payments.models import MakerspacePaymentSettings
        return MakerspacePaymentSettings.for_makerspace(settings.makerspace).default_currency


class ShopReceiptLineSerializer(serializers.Serializer):
    label = serializers.CharField()
    sku = serializers.CharField(allow_blank=True)
    quantity = serializers.IntegerField()
    unit_amount = MoneyField(**MONEY)
    discount_amount = MoneyField(**MONEY)
    line_total = MoneyField(**MONEY)
    hsn_code = serializers.CharField(allow_blank=True)
    tax_rate_bps = serializers.IntegerField(allow_null=True)
    tax_amount = MoneyField(**MONEY, allow_null=True)


class ShopReceiptSerializer(serializers.Serializer):
    order_id = serializers.IntegerField()
    space_name = serializers.CharField()
    supplier_gstin = serializers.CharField(allow_blank=True)
    document_number = serializers.CharField(allow_blank=True)
    document_title = serializers.CharField(allow_blank=True)
    issued_at = serializers.DateTimeField(allow_null=True)
    space_timezone = serializers.CharField(required=False, allow_blank=True, help_text="Dates print on this clock.")
    buyer_name = serializers.CharField(allow_blank=True)
    pickup_code = serializers.CharField()
    channel = serializers.CharField()
    currency = serializers.CharField()
    lines = ShopReceiptLineSerializer(many=True)
    subtotal = MoneyField(**MONEY)
    discount_total = MoneyField(**MONEY)
    tax_total = MoneyField(**MONEY)
    total = MoneyField(**MONEY)
    #: False when the tax was added on top of the subtotal (line-web-04a-r3 F5); absent from older payloads.
    tax_inclusive = serializers.BooleanField(required=False)
    waived = serializers.BooleanField(required=False, help_text="Settled by a waiver: nothing was charged.")
    status = serializers.CharField()
    paid = serializers.BooleanField()
    method = serializers.CharField(allow_blank=True)
    notes = serializers.ListField(child=serializers.CharField())


class ShopReceiptEmailSerializer(serializers.Serializer):
    email = serializers.EmailField(required=False, allow_blank=True, max_length=254)
    confirm_other_address = serializers.BooleanField(
        required=False, default=False, help_text="Needed to send to an address that is not the order's own.")


class ShopReceiptDeliverySerializer(serializers.Serializer):
    sent = serializers.BooleanField()
    reason = serializers.ChoiceField(
        choices=["email_off", "address_blocked", "limit_reached", "opted_out", "failed", "already_sent"],
        allow_blank=True)
    sent_at = serializers.DateTimeField(required=False, help_text="With already_sent: when it went.")


class ShopSaleSerializer(ShopStaffOrderSerializer):
    """A desk sale; ``receipt`` is present when an address was given."""

    receipt = ShopReceiptDeliverySerializer(required=False, source="receipt_delivery")

    class Meta(ShopStaffOrderSerializer.Meta):
        fields = [*ShopStaffOrderSerializer.Meta.fields, "receipt"]

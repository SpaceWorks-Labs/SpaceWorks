"""Decision 223 serializers. Each audience gets its own shape so privacy is structural.

* Holder (`HolderPassSerializer`): their own pass, what it allows, the waiver step, the join prompt.
* Sponsor (`SponsorGuestSerializer`): only guests who accepted or used their pass; the DISPLAY NAME they chose,
  or their masked e-mail address when it is blank (never the account's legal name); the pass date, status and whether
  items are outstanding. Never the guest's other contact details, history or payments.
* Staff (`StaffPassSerializer`): the roster row for manage_members holders.
"""
from django.utils import timezone
from rest_framework import serializers
from apps.core.input_bounds import MaxItemsValidator

from apps.makerspaces.guest_pass_policy import POLICY_FIELDS
from apps.makerspaces.models import DayPassProduct, GuestPass, GuestPassPolicy
from apps.makerspaces.serializers_memberships import MemberWaiverResponseSerializer
from apps.makerspaces.serializers_community import user_name
from django.utils.translation import gettext
from apps.hardware_requests.constants import ACTIVE_LOAN_STATUSES

MODES = {
    "borrow": GuestPassPolicy.Borrowing.values, "machines": GuestPassPolicy.Machines.values,
}


def effective_status(row, now=None):
    """Stored status, except a live pass past its window reads `expired` even before a sweep."""
    now = now or timezone.now()
    if row.status in GuestPass.LIVE_STATUSES and row.valid_until <= now:
        return GuestPass.Status.EXPIRED
    return row.status


def payment_status(row):
    if row.kind != GuestPass.Kind.DAY:  # "priced" = a charge exists, never the product's current amount
        return None
    from apps.payments.models import Payment
    return Payment.objects.filter(makerspace_id=row.makerspace_id, subject_id=row.pk,
                                  subject_type=Payment.SubjectType.GUEST_PASS).values_list("status", flat=True).first()


def masked_email(address):
    """`a***@example.test`: enough for the member who typed the address to recognise it."""
    local, at, domain = (address or "").partition("@")
    return f"{local[:1]}***@{domain}" if at and local else ""


class _PassBase(serializers.Serializer):
    id = serializers.IntegerField()
    kind = serializers.ChoiceField(choices=GuestPass.Kind.choices)
    status = serializers.SerializerMethodField()
    valid_from = serializers.DateTimeField()
    valid_until = serializers.DateTimeField()

    def get_status(self, row) -> str:
        return effective_status(row)


class HolderPassSerializer(_PassBase):
    entitlements = serializers.JSONField()
    sponsor_name = serializers.SerializerMethodField()
    waiver_accepted = serializers.SerializerMethodField()
    waiver_required = serializers.SerializerMethodField()
    payment_status = serializers.SerializerMethodField()
    wallet_platforms = serializers.SerializerMethodField()
    code = serializers.SerializerMethodField(
        help_text="The code to show at the desk. Empty when the pass is revoked, over, converted or not paid yet.")

    def get_code(self, row) -> str:
        from apps.card_designs.wallet.guest import code_for
        return code_for(row)

    def get_wallet_platforms(self, row) -> list[str]:
        # Decision 223(k)/(l) hook (lane L4): which "Add to wallet" buttons this pass may show.
        from apps.card_designs.wallet.guest import platforms_for
        return platforms_for(row)

    def get_sponsor_name(self, row) -> str:
        return user_name(row.sponsor, include_username=False)

    def get_waiver_accepted(self, row) -> bool:
        return row.accepted_waiver_id is not None

    def get_waiver_required(self, row) -> bool:
        from apps.makerspaces.guest_pass_policy import policy_for
        from apps.makerspaces.models import MakerspaceWaiver
        return bool(policy_for(row.makerspace).waiver_required_on_site
                    and MakerspaceWaiver.objects.filter(makerspace_id=row.makerspace_id, is_active=True).exists())

    def get_payment_status(self, row) -> str | None:
        return payment_status(row)


class HolderPassListSerializer(serializers.Serializer):
    # The standard page (line-web-02-r3 F9); `passes` repeats `results` for clients that predate it.
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = HolderPassSerializer(many=True)
    passes = HolderPassSerializer(many=True)
    visits_30d = serializers.IntegerField()
    join_threshold = serializers.IntegerField()
    should_prompt_join = serializers.BooleanField()


class SponsorGuestSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    guest_name = serializers.SerializerMethodField()
    pass_date = serializers.DateField()
    status = serializers.SerializerMethodField()
    items_outstanding = serializers.SerializerMethodField()

    def get_guest_name(self, row) -> str:
        return row.holder.display_name.strip() or masked_email(row.holder.email)

    def get_status(self, row) -> str:
        return effective_status(row)

    def get_items_outstanding(self, row) -> bool:
        from apps.hardware_requests.models import HardwareRequest
        return HardwareRequest.objects.filter(
            makerspace_id=row.makerspace_id, requester_id=row.holder_id, created_at__gte=row.valid_from,
            status__in=list(ACTIVE_LOAN_STATUSES)).exists()


class SponsorGuestPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = SponsorGuestSerializer(many=True)


class SponsorInputSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    operation_id = serializers.CharField(max_length=64, required=False, allow_blank=False)


class SponsorWithdrawSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)


class SponsorInviteSerializer(serializers.Serializer):
    email = serializers.CharField(help_text="As you typed it.")
    invited_at = serializers.DateTimeField(source="created_at")
    ends_at = serializers.DateTimeField(source="valid_until", help_text="When the place is free again by itself.")


class SponsorResultSerializer(serializers.Serializer):
    detail = serializers.CharField()


class WaiverAcceptSerializer(serializers.Serializer):
    accepted = serializers.BooleanField()
    # The version on screen (P7-F11). Omitted keeps today's behaviour: the active waiver is stamped.
    version = serializers.CharField(required=False, allow_blank=True, max_length=64)

    def validate_accepted(self, value):
        if value is not True:
            raise serializers.ValidationError(gettext("The waiver must be explicitly accepted."))
        return value


class WaiverChangedSerializer(serializers.Serializer):
    code = serializers.CharField()
    detail = serializers.CharField()
    waiver = MemberWaiverResponseSerializer()


class RevokeInputSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class StaffPassSerializer(_PassBase):
    holder_id = serializers.IntegerField()
    holder_name = serializers.SerializerMethodField()
    holder_email = serializers.SerializerMethodField()
    holder_is_walk_in = serializers.BooleanField(
        source="holder.is_walk_in", help_text="True: staff typed the e-mail address at the desk and nobody confirmed it.")
    sponsor_id = serializers.IntegerField(allow_null=True)
    sponsor_name = serializers.SerializerMethodField()
    product_id = serializers.IntegerField(allow_null=True)
    entitlements = serializers.JSONField()
    waiver_version = serializers.CharField(allow_null=True)
    waiver_accepted_at = serializers.DateTimeField(allow_null=True)
    payment_status = serializers.SerializerMethodField()
    revoked_at = serializers.DateTimeField(allow_null=True)
    revoked_reason = serializers.CharField()
    converted_membership_id = serializers.IntegerField(allow_null=True)
    created_at = serializers.DateTimeField()

    def get_holder_name(self, row) -> str:
        return user_name(row.holder)

    def get_holder_email(self, row) -> str:
        return row.holder.email or ""

    def get_sponsor_name(self, row) -> str:
        return user_name(row.sponsor)

    def get_payment_status(self, row) -> str | None:
        return payment_status(row)


class StaffIssueSerializer(serializers.Serializer):
    holder_email = serializers.EmailField(max_length=254, required=False)
    holder_id = serializers.IntegerField(required=False, min_value=1)
    sponsor_id = serializers.IntegerField(required=False, min_value=1)
    day = serializers.DateField(required=False)
    operation_id = serializers.CharField(max_length=64, required=False, allow_blank=False)

    def validate(self, attrs):
        if bool(attrs.get("holder_email")) == bool(attrs.get("holder_id")):
            raise serializers.ValidationError(gettext("Give exactly one of holder_email or holder_id."))
        return attrs


class DeskSaleSerializer(StaffIssueSerializer):
    product_id = serializers.IntegerField(min_value=1)
    sponsor_id = None


class PurchaseSerializer(serializers.Serializer):
    day = serializers.DateField(required=False)
    operation_id = serializers.CharField(max_length=64, required=False, allow_blank=False)


class PurchaseResultSerializer(serializers.Serializer):
    pass_id = serializers.IntegerField()
    status = serializers.CharField()
    payment_id = serializers.IntegerField(allow_null=True)
    payment_status = serializers.CharField(allow_null=True)
    amount = serializers.CharField()
    currency = serializers.CharField(allow_blank=True)


class DayPassProductSerializer(serializers.ModelSerializer):
    class Meta:
        model = DayPassProduct
        fields = ["id", "name", "amount", "currency", "entitlements", "daily_cap", "is_public", "is_active",
                  "archived_at"]
        read_only_fields = ["id", "archived_at"]
        extra_kwargs = {"entitlements": {"validators": [MaxItemsValidator(2)]}}

    def validate_entitlements(self, value):
        if not isinstance(value, dict) or set(value) - {"borrow", "machines"}:
            raise serializers.ValidationError(gettext("Use only the keys borrow and machines."))
        for key, allowed in MODES.items():
            if key in value and value[key] not in allowed:
                raise serializers.ValidationError(gettext("%(key)s must be one of %(allowed)s.") % {"key": key, "allowed": allowed})
        return value


class PublicDayPassSerializer(serializers.ModelSerializer):
    """What a visitor sees: name and price. No cap, no sales count, no entitlements."""

    class Meta:
        model = DayPassProduct
        fields = ["id", "name", "amount", "currency"]


class MemberDayPassSerializer(PublicDayPassSerializer):
    """persona-fx-public F9: a signed-in buyer also sees what the pass allows; the public list still does not."""

    class Meta(PublicDayPassSerializer.Meta):
        fields = [*PublicDayPassSerializer.Meta.fields, "entitlements"]


class GuestPassPolicySerializer(serializers.ModelSerializer):
    class Meta:
        model = GuestPassPolicy
        fields = list(POLICY_FIELDS)

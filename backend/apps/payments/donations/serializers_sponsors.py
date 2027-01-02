"""Staff shapes for sponsors, tiers, perks, sponsorship charges and event links."""

from django.db import IntegrityError, transaction
from django.utils.translation import gettext
from rest_framework import serializers
from apps.payments.money_fields import MoneyField

from apps.accounts.concealed_fields import ConcealedPrimaryKeyRelatedField
from apps.accounts.pii_presentation import PiiMaskingSerializerMixin
from apps.accounts.rbac import Action
from apps.makerspaces.colleague_names import on_page, staff_name

from .models import Sponsor, SponsorEventLink, SponsorPerk, SponsorshipCharge, SponsorTier

READERS = (Action.MANAGE_DONATIONS, Action.VIEW_FINANCE)


class TierSerializer(serializers.ModelSerializer):
    class Meta:
        model = SponsorTier
        fields = ("id", "name", "rank", "amount", "currency", "description", "created_at")
        read_only_fields = ("id", "currency", "created_at")

    # The space is not a serializer field, so DRF builds no validator for the per-space name:
    # the constraint itself decides (which also settles a race), answered as a 400 on `name`.
    def create(self, validated_data):
        return self._unique_name(super().create, validated_data)

    def update(self, instance, validated_data):
        return self._unique_name(super().update, instance, validated_data)

    def _unique_name(self, write, *args):
        try:
            with transaction.atomic():
                return write(*args)
        except IntegrityError as exc:
            if "sponsor_tier_name_unique" not in str(exc):
                raise
            raise serializers.ValidationError(
                {"name": gettext("There is already a sponsor tier with this name.")}) from exc


class _SpaceScopedRelations:
    """Related ids resolve inside the addressed makerspace only (`context["makerspace_id"]`).

    A foreign or missing id then answers the one canonical 404 (decision 733/1084). The staff views
    always pass the space; a serializer built without one resolves nothing (fail closed).
    """

    def _scope_relations(self, fields):
        space_id = self.context.get("makerspace_id")
        for name, model in self.scoped_relations.items():
            if name in fields:
                fields[name].queryset = (model.objects.filter(makerspace_id=space_id)
                                         if space_id is not None else model.objects.none())
        if "organization" in fields:
            from apps.organizations.models import Organization, OrganizationMakerspace

            linked = OrganizationMakerspace.objects.filter(makerspace_id=space_id).values("organization_id")
            fields["organization"].queryset = (Organization.objects.filter(pk__in=linked)
                                               if space_id is not None else Organization.objects.none())
        return fields


class PerkSerializer(_SpaceScopedRelations, serializers.ModelSerializer):
    scoped_relations = {"tier": SponsorTier, "sponsor": Sponsor}
    tier = ConcealedPrimaryKeyRelatedField(queryset=SponsorTier.objects.all(), required=False, allow_null=True)
    sponsor = ConcealedPrimaryKeyRelatedField(queryset=Sponsor.objects.all(), required=False, allow_null=True)
    fulfilled_by_name = serializers.SerializerMethodField()

    class Meta:
        model = SponsorPerk
        fields = ("id", "tier", "sponsor", "source_perk", "description", "due_on", "fulfilled_at", "fulfilled_by",
                  "fulfilled_by_name", "note", "created_at")
        read_only_fields = ("id", "source_perk", "fulfilled_at", "fulfilled_by", "created_at")
        # The copied-once rule is a database constraint the service keeps; DRF's generated
        # unique-together check would demand `source_perk`, which callers never send.
        validators = []

    def get_fields(self):
        return self._scope_relations(super().get_fields())

    def get_fulfilled_by_name(self, obj) -> str:
        user = obj.fulfilled_by
        return staff_name(self.context, obj.makerspace_id, READERS, user,
                          (user.display_name or user.username) if user else "")

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not on_page(self.context, instance.makerspace_id, READERS).knows_staff(instance.fulfilled_by_id):
            data["fulfilled_by"] = None  # the account id tells as much as the name (decision 2375)
        return data


class SponsorSerializer(_SpaceScopedRelations, PiiMaskingSerializerMixin, serializers.ModelSerializer):
    scoped_relations = {"tier": SponsorTier}
    tier = ConcealedPrimaryKeyRelatedField(queryset=SponsorTier.objects.all(), required=False, allow_null=True)
    tier_name = serializers.CharField(source="tier.name", default="", read_only=True)
    logo_url = serializers.SerializerMethodField()
    perks_open = serializers.SerializerMethodField()

    class Meta:
        model = Sponsor
        fields = ("id", "name", "organization", "tier", "tier_name", "logo_url", "website_url", "blurb",
                  "contact_name", "contact_email", "contact_phone", "starts_on", "ends_on", "show_on_wall",
                  "perks_open", "created_at", "updated_at", "archived_at")
        read_only_fields = ("id", "logo_url", "created_at", "updated_at", "archived_at")
        extra_kwargs = {"contact_name": {"max_length": 200}, "contact_email": {"max_length": 254},
                        "contact_phone": {"max_length": 40}}

    def get_fields(self):
        fields = self._scope_relations(super().get_fields())
        # `organization` is synthesized from the model FK; a foreign id answers the same 404 as a missing one.
        fields["organization"] = ConcealedPrimaryKeyRelatedField(
            queryset=fields["organization"].queryset, required=False, allow_null=True)
        return fields

    def get_logo_url(self, obj) -> str:
        from apps.inventory.public_image_storage import public_url

        return public_url(obj.logo_key) if obj.logo_key else ""

    def get_perks_open(self, obj) -> int:
        return obj.perks.filter(fulfilled_at__isnull=True).count()

    def validate(self, data):
        start = data.get("starts_on", getattr(self.instance, "starts_on", None))
        end = data.get("ends_on", getattr(self.instance, "ends_on", None))
        if start and end and end < start:
            raise serializers.ValidationError({"ends_on": gettext("A sponsorship must end after it starts.")})
        return data


class ChargeCreateSerializer(serializers.Serializer):
    amount = MoneyField(max_digits=13, decimal_places=3, min_value=1)
    description = serializers.CharField(required=False, allow_blank=True, max_length=200, default="")
    # Hack-money G8: the payment may be for one event of this space, and earmarked for its prize pool.
    event_id = serializers.IntegerField(min_value=1, required=False, allow_null=True, default=None)
    earmark = serializers.ChoiceField(choices=("general", "prize_pool"), required=False, default="general",
                                      help_text="prize_pool needs event_id: the money funds that event's prizes.")

    def validate(self, attrs):
        if attrs["earmark"] == "prize_pool" and not attrs.get("event_id"):
            raise serializers.ValidationError({"event_id": gettext("Choose the event whose prize pool this funds.")})
        return attrs


class ChargeSerializer(serializers.ModelSerializer):
    event_title = serializers.SerializerMethodField()
    payment_id = serializers.SerializerMethodField()
    payment_status = serializers.SerializerMethodField()

    class Meta:
        model = SponsorshipCharge
        fields = ("id", "sponsor", "amount", "currency", "description", "event", "event_title", "earmark", "payment_id",
                  "payment_status", "created_at")

    def get_event_title(self, obj) -> str | None:
        event = obj.event if obj.event_id else None
        return event.title if event is not None and event.makerspace_id == obj.makerspace_id else None

    def _payment(self, obj):
        from apps.payments.models import Payment

        payments = self.context.setdefault("sponsorship_payments", {})
        key = (obj.makerspace_id, obj.pk)
        if key not in payments:
            payments[key] = Payment.objects.filter(makerspace_id=obj.makerspace_id, subject_type="sponsorship",
                                                  subject_id=obj.pk).first()
        return payments[key]

    def get_payment_id(self, obj) -> int | None:
        payment = self._payment(obj)
        return payment.pk if payment else None

    def get_payment_status(self, obj) -> str:
        payment = self._payment(obj)
        return payment.status if payment else ""


class ChargeEventOptionsQuery(serializers.Serializer):
    q = serializers.CharField(max_length=200, required=False, allow_blank=True)
    page = serializers.IntegerField(min_value=1, required=False)


class ChargeEventOptionSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    title = serializers.CharField()
    starts_at = serializers.DateTimeField()


class ChargeEventOptionsPage(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = ChargeEventOptionSerializer(many=True)


class EventLinkCreateSerializer(serializers.Serializer):
    event_sponsor = serializers.IntegerField(min_value=1, max_value=9223372036854775807)


class EventLinkSerializer(serializers.ModelSerializer):
    event_id = serializers.IntegerField(source="event_sponsor.event_id", read_only=True)
    event_title = serializers.CharField(source="event_sponsor.event.title", read_only=True)
    label = serializers.CharField(source="event_sponsor.label", read_only=True)

    class Meta:
        model = SponsorEventLink
        fields = ("id", "sponsor", "event_sponsor", "event_id", "event_title", "label", "created_at")


class EventSponsorChoiceSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    label = serializers.CharField()
    event_id = serializers.IntegerField()
    event_title = serializers.CharField()
    active = serializers.BooleanField()
    linked_sponsor_id = serializers.IntegerField(allow_null=True)


class FulfilSerializer(serializers.Serializer):
    fulfilled = serializers.BooleanField(default=True)
    note = serializers.CharField(required=False, allow_blank=True, max_length=300, default="")

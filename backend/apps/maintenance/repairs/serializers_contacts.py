"""Technician directory payloads. Contact PII is masked for a superadmin without a window."""

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.accounts.pii_presentation import MASK, PiiMaskingSerializerMixin
from apps.core.ascii_int import MAX_BIGINT

from .channels import consented
from .models_contacts import CHANNELS, TechnicianContact, TechnicianDefault


class TechnicianCoverageRowSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["machine_type", "inventory", "room"])
    id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)
    label = serializers.CharField(read_only=True)


class TechnicianConsentSerializer(serializers.Serializer):
    email = serializers.BooleanField()
    telegram = serializers.BooleanField()
    whatsapp = serializers.BooleanField()
    sms = serializers.BooleanField()


class TechnicianContactSerializer(PiiMaskingSerializerMixin, serializers.ModelSerializer):
    person_id = serializers.IntegerField(read_only=True, allow_null=True)
    coverage = serializers.SerializerMethodField()
    consent = serializers.SerializerMethodField()
    opt_in_pending = serializers.SerializerMethodField()
    outside_my_unit = serializers.SerializerMethodField()

    class Meta:
        model = TechnicianContact
        fields = ["id", "kind", "person_id", "name", "email", "phone", "telegram_handle", "channels", "notes",
                  "is_archived", "coverage", "consent", "opt_in_pending", "outside_my_unit",
                  "created_at", "updated_at"]
        read_only_fields = fields

    def get_outside_my_unit(self, row) -> bool:
        """A person the reader's unit limit does not reach: named, with no contact details, no notes and no changes."""
        reach = self.context.get("reach")
        return reach is not None and bool(row.person_id) and row.person_id not in reach

    def to_representation(self, row):
        data = super().to_representation(row)
        if data["outside_my_unit"]:
            data.update({name: MASK for name in ("email", "phone", "telegram_handle") if data[name]})
            data["notes"] = ""  # free text: it may hold a number or an address
        return data

    @extend_schema_field(TechnicianCoverageRowSerializer(many=True))
    def get_coverage(self, row):
        out = []
        for item in row.coverage.all():
            target = item.machine_type if item.kind == "machine_type" else item.room
            out.append({"kind": item.kind, "id": getattr(target, "pk", None),
                        "label": getattr(target, "name", "") or "All inventory"})
        return out

    @extend_schema_field(TechnicianConsentSerializer)
    def get_consent(self, row):
        return {channel: consented(row, channel) for channel in CHANNELS}

    def get_opt_in_pending(self, row) -> bool:
        from django.utils import timezone
        return bool(row.opt_in_expires_at and row.opt_in_expires_at > timezone.now())


class TechnicianContactWriteSerializer(serializers.Serializer):
    person_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=MAX_BIGINT)
    name = serializers.CharField(required=False, allow_blank=True, max_length=200)
    email = serializers.EmailField(required=False, allow_blank=True, max_length=254)
    phone = serializers.RegexField(r"^\+?[0-9 ()-]{0,31}$", required=False, allow_blank=True)
    telegram_handle = serializers.CharField(required=False, allow_blank=True, max_length=64)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=4000)
    channels = serializers.ListField(child=serializers.ChoiceField(choices=list(CHANNELS)), required=False, max_length=10)
    coverage = TechnicianCoverageRowSerializer(many=True, required=False, max_length=200)


class TechnicianOptInLinkSerializer(serializers.Serializer):
    url = serializers.CharField()
    telegram_start = serializers.CharField()
    expires_at = serializers.DateTimeField()
    emailed = serializers.BooleanField()


class TechnicianConsentWithdrawSerializer(serializers.Serializer):
    channel = serializers.ChoiceField(choices=["telegram", "whatsapp", "sms"])


class TechnicianDefaultSerializer(serializers.ModelSerializer):
    contact_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)
    machine_type_id = serializers.IntegerField(allow_null=True, required=False, min_value=1, max_value=9223372036854775807)
    room_id = serializers.IntegerField(allow_null=True, required=False, min_value=1, max_value=9223372036854775807)

    class Meta:
        model = TechnicianDefault
        fields = ["id", "area", "machine_type_id", "room_id", "contact_id"]
        read_only_fields = ["id"]


class TechnicianOptInPageSerializer(serializers.Serializer):
    makerspace_name = serializers.CharField()
    technician_name = serializers.CharField()
    has_phone = serializers.BooleanField()
    consent = TechnicianConsentSerializer()
    telegram_start = serializers.CharField(allow_null=True, help_text="Null when this link has no Telegram command.")


class TechnicianOptInAcceptSerializer(serializers.Serializer):
    channels = serializers.ListField(child=serializers.ChoiceField(choices=["whatsapp", "sms"]), min_length=1)

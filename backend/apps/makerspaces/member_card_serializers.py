from django.utils.translation import gettext_lazy
from rest_framework import serializers

from apps.accounts import rbac
from apps.accounts.pii_presentation import mask_data, pii_visible
from apps.makerspaces.member_card_storage import PHOTO_CONSENT_VERSION, PHOTO_CONSENT_VERSIONS
from config.locale_registry import django_languages
from apps.makerspaces.member_card_services import REISSUE_REASONS
from apps.makerspaces.models import MemberCard
from apps.makerspaces.models_member_cards import MEMBER_REVOKE_REASONS


class MemberCardSerializer(serializers.ModelSerializer):
    """Never carries the photo key or a URL that outlives the response."""

    membership_id = serializers.IntegerField(read_only=True, allow_null=True)
    is_active = serializers.BooleanField(read_only=True)
    photo_set = serializers.SerializerMethodField()
    qr_active = serializers.SerializerMethodField()
    # Release 2 L3: the printed number (L4 pattern), valid-until, and open photo requests.
    number_display = serializers.SerializerMethodField()
    valid_until = serializers.SerializerMethodField()
    photo_request_open = serializers.SerializerMethodField()

    class Meta:
        model = MemberCard
        fields = (
            "id", "card_number", "number_display", "printed_name", "membership_id", "is_active", "photo_set",
            "photo_consent_at", "qr_active", "print_count", "last_printed_at", "issued_at", "valid_until",
            "photo_request_open", "last_emailed_at", "revoked_at", "revoked_reason", "created_at", "updated_at",
            "photo_review_state", "photo_review_note", "photo_reprint_needed",
        )
        read_only_fields = fields

    def to_representation(self, instance):
        data = super().to_representation(instance)
        viewer = getattr(self.context.get("request"), "user", None)
        if not pii_visible(viewer, instance.makerspace_id):
            mask_data(data, ("photo_review_note",))
        return data

    def get_photo_set(self, obj) -> bool:
        return bool(obj.photo_object_key)

    def get_qr_active(self, obj) -> bool:
        return getattr(obj, "_qr_active", None) is not False and obj.is_active

    def get_number_display(self, obj) -> str:
        from apps.makerspaces.membership_number import display_number
        membership = obj.membership
        if membership is not None and membership.member_number:
            return display_number(membership)
        return str(obj.card_number)

    def get_valid_until(self, obj) -> str:
        from apps.card_designs.holders_member import fmt_date, term_state
        if obj.membership is None or not obj.is_active:
            return ""
        state, term = term_state(obj.membership)
        return fmt_date(term.ends_at, makerspace=obj.makerspace) if term else ("No end date" if state == "open" else "Expired")

    def get_photo_request_open(self, obj) -> bool:
        from apps.card_designs.models import CardPhotoRequest
        return CardPhotoRequest.objects.filter(member_card=obj, resolved_at__isnull=True).exists()


class MemberCardAdminSerializer(MemberCardSerializer):
    """The staff list and staff actions. The holder's own endpoints use the parent, which has no staff note."""
    revoked_note = serializers.CharField(read_only=True, help_text=(
        "Why staff revoked the card, in their own words. Hidden from staff who may not manage member cards."))

    class Meta(MemberCardSerializer.Meta):
        fields = MemberCardSerializer.Meta.fields + ("revoked_note",)
        read_only_fields = fields

    def to_representation(self, instance):
        data = super().to_representation(instance)
        viewer = getattr(self.context.get("request"), "user", None)
        # Nobody reads the note about their own card: their data file sends them to the privacy contact for it too.
        own = instance.membership is not None and viewer is not None and instance.membership.user_id == viewer.pk
        if own or not (pii_visible(viewer, instance.makerspace_id) and self._manages(viewer, instance.makerspace_id)):
            mask_data(data, ("revoked_note",))
        return data

    def _manages(self, viewer, makerspace_id):
        known = self.context.setdefault("manages_member_cards", {})
        if makerspace_id not in known:
            known[makerspace_id] = viewer is not None and rbac.can(viewer, rbac.Action.MANAGE_MEMBER_CARDS, makerspace_id)
        return known[makerspace_id]


class MemberCardIssueSerializer(serializers.Serializer):
    printed_name = serializers.CharField(max_length=200, required=False, allow_blank=True)


class MemberCardReissueSerializer(serializers.Serializer):
    reason = serializers.ChoiceField(choices=[(r, r) for r in REISSUE_REASONS])


class MemberCardRevokeSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=32, required=False, allow_blank=True, help_text=(
        f"One of: {', '.join(MEMBER_REVOKE_REASONS)}. Any other value is stored as \"other\"; write your own words in `note`."))
    # Release 2 L3: staff must say why (stored encrypted on the card, never in audit meta).
    note = serializers.CharField(max_length=500, min_length=3)


class MemberCardOwnUpdateSerializer(serializers.Serializer):
    printed_name = serializers.CharField(max_length=200, allow_blank=True)


class MemberCardPhotoPresignSerializer(serializers.Serializer):
    """Declare size in bytes; PUT-only storage requires it (400 upload_size_required)."""
    size = serializers.IntegerField(required=False, min_value=1)
    content_type = serializers.CharField(max_length=64)


class PhotoConsentRecordSerializer(serializers.Serializer):
    """Decision 2099: the consent text version and the language it was shown in. Both optional: an absent version
    (mobile, older clients) records the current one, an absent locale records ""."""
    consent_version = serializers.ChoiceField(
        choices=sorted(PHOTO_CONSENT_VERSIONS), required=False,
        error_messages={"invalid_choice": gettext_lazy("This consent text is out of date. Reload and agree again.")})
    consent_locale = serializers.ChoiceField(choices=django_languages(), required=False)

    def consent_record(self):
        data = self.validated_data
        return {"consent_version": data.get("consent_version", PHOTO_CONSENT_VERSION),
                "consent_locale": data.get("consent_locale", "")}


class MemberCardPhotoFinalizeSerializer(PhotoConsentRecordSerializer):
    object_key = serializers.CharField(max_length=300)
    content_type = serializers.CharField(max_length=64)
    consent = serializers.BooleanField()


class MemberCardPrintSerializer(serializers.Serializer):
    card_ids = serializers.ListField(child=serializers.IntegerField(min_value=1, max_value=9223372036854775807), required=False, allow_empty=True, max_length=1000)
    preset = serializers.ChoiceField(choices=[("sheet", "sheet"), ("single", "single")], required=False, default="sheet")


class MemberCardResolveSerializer(serializers.Serializer):
    # A 32-hex desk payload, or (release 2 L3) a scanned check link / token.
    payload = serializers.CharField(max_length=300)


class MemberCardResolveResultSerializer(serializers.Serializer):
    outcome = serializers.ChoiceField(choices=[("ok", "ok"), ("revoked", "revoked"), ("inactive", "inactive")])
    card_id = serializers.IntegerField(required=False)
    card_number = serializers.IntegerField(required=False)
    printed_name = serializers.CharField(required=False, allow_blank=True)
    membership_id = serializers.IntegerField(required=False)
    membership_status = serializers.CharField(required=False)
    photo_url = serializers.CharField(required=False, allow_null=True)


class MemberCardTemplateSerializer(serializers.Serializer):
    version = serializers.IntegerField(required=False, min_value=0, max_value=1000000)
    page = serializers.CharField(required=False, max_length=20)
    orientation = serializers.CharField(required=False, max_length=20)
    card_width_mm = serializers.FloatField(required=False, min_value=0, max_value=400)
    card_height_mm = serializers.FloatField(required=False, min_value=0, max_value=400)
    margin_mm = serializers.FloatField(required=False, min_value=0, max_value=400)
    gap_mm = serializers.FloatField(required=False, min_value=0, max_value=400)
    front_fields = serializers.ListField(child=serializers.CharField(max_length=50), required=False, max_length=20)
    back_text = serializers.CharField(required=False, allow_blank=True, max_length=600)
    include_photo = serializers.BooleanField(required=False)
    include_qr = serializers.BooleanField(required=False)
    name_font_size_pt = serializers.IntegerField(required=False, min_value=5, max_value=40)
    font_size_pt = serializers.IntegerField(required=False, min_value=5, max_value=40)
    crop_marks = serializers.BooleanField(required=False)

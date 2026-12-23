"""ID-programme serializers. Holder name/email/answers/reasons are scoped PII: masked for a
superadmin without a PII window, and masked for VIEW-only staff (SPEC §9)."""
from rest_framework import serializers

from apps.accounts import rbac
from apps.accounts.pii_presentation import PiiMaskingSerializerMixin
from apps.admin_api.import_sources import ImportSourceSerializer

from .imports import MAX_BYTES, csv_size_error
from .models import IdProgramme, IdProgrammeCard
from apps.core.input_bounds import MaxItemsValidator

MASK = "••••"
CARD_STATUSES = IdProgrammeCard.Status.values


class IdProgrammeSerializer(serializers.ModelSerializer):
    counts = serializers.SerializerMethodField()
    can_manage = serializers.SerializerMethodField()
    organization_slug = serializers.CharField(source="organization.slug", read_only=True)
    version = serializers.SerializerMethodField(
        help_text="Send back on PATCH; a stale one answers 409 `stale_version` with the current programme.")

    class Meta:
        model = IdProgramme
        fields = ("id", "organization", "organization_slug", "makerspace", "name", "slug", "description", "status",
                  "registration_open",
                  "requires_approval", "id_prefix", "next_sequence", "validity_mode", "valid_until", "validity_days",
                  "photo_mode", "form_schema", "public_verify", "email_daily_cap", "counts", "can_manage",
                  "archived_at", "created_at", "updated_at", "version")
        read_only_fields = ("id", "organization", "organization_slug", "makerspace", "slug", "next_sequence", "counts",
                            "can_manage", "archived_at", "version",
                            "created_at", "updated_at")
        extra_kwargs = {"description": {"max_length": 10000}, "form_schema": {"validators": [MaxItemsValidator(200)]}}

    def get_counts(self, obj) -> dict:
        if hasattr(obj, "count_pending_cards"):
            rows = {status: getattr(obj, f"count_{status}_cards") for status in CARD_STATUSES}
        else:
            from django.db.models import Count
            rows = dict(obj.cards.values_list("status").annotate(total=Count("id")))
        return {"all": sum(rows.values()), **{status: rows.get(status, 0) for status in CARD_STATUSES}}

    def get_version(self, obj) -> str:
        from .services import settings_version
        return settings_version(obj)

    def get_can_manage(self, obj) -> bool:
        request = self.context.get("request")
        return rbac.can(getattr(request, "user", None), rbac.Action.MANAGE_ID_PROGRAMMES, obj.makerspace_id)


class IdProgrammeCreateSerializer(serializers.Serializer):
    makerspace_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)
    name = serializers.CharField(min_length=2, max_length=80)
    preset = serializers.ChoiceField(choices=("", "students", "volunteers", "staff"), required=False, default="")


class IdProgrammeCardSerializer(PiiMaskingSerializerMixin, serializers.ModelSerializer):
    linked = serializers.SerializerMethodField()
    photo_set = serializers.SerializerMethodField()
    answers = serializers.SerializerMethodField()

    class Meta:
        model = IdProgrammeCard
        fields = ("id", "programme", "name", "email", "answers", "status", "status_reason", "source", "id_number",
                  "issued_at", "expires_at", "revoked_at", "last_emailed_at", "linked", "photo_set", "created_at")
        read_only_fields = fields

    def get_linked(self, obj) -> bool:
        return obj.user_id is not None

    def get_photo_set(self, obj) -> bool:
        return bool(obj.photo_object_key)

    def get_answers(self, obj) -> dict:
        from .holders import answers
        return answers(obj)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        viewer = getattr(request, "user", None)
        if not rbac.can(viewer, rbac.Action.MANAGE_ID_PROGRAMMES, instance.makerspace_id):
            # VIEW_ID_PROGRAMMES sees who is in the programme, never their contact or answers.
            data.update(email=MASK, answers={}, status_reason="")
            data["pii_masked"] = True
        return data


class IdProgrammeCardCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    email = serializers.EmailField(max_length=254)
    answers = serializers.DictField(child=serializers.CharField(allow_blank=True, max_length=10000), required=False, validators=[MaxItemsValidator(200)])


class IdProgrammeCardEditSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120, required=False)
    answers = serializers.DictField(child=serializers.CharField(allow_blank=True, max_length=10000), required=False, validators=[MaxItemsValidator(200)])


class DecisionSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=("approve", "reject", "revoke", "reinstate", "renew"))
    ids = serializers.ListField(child=serializers.IntegerField(min_value=1, max_value=9223372036854775807), required=False, max_length=500)
    all = serializers.BooleanField(default=False)
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True)


class ImportPreviewSerializer(ImportSourceSerializer):
    upload_field = "content"
    content = serializers.CharField(
        required=False, max_length=MAX_BYTES,
        help_text="With source `file` (the default): the CSV file's text (UTF-8, up to 2 MB).",
    )

    def to_internal_value(self, data):
        try:
            return super().to_internal_value(data)
        except serializers.ValidationError as exc:
            if "max_length" not in exc.get_codes().get("content", ()):
                raise
            details = dict(exc.detail)
            del details["content"]
            details.update(csv_size_error().detail)
            raise serializers.ValidationError(details) from exc


class ImportCommitSerializer(ImportPreviewSerializer):
    mapping = serializers.DictField(child=serializers.IntegerField(allow_null=True, min_value=0, max_value=1000), validators=[MaxItemsValidator(200)])
    approve = serializers.BooleanField(default=False)
    dry_run = serializers.BooleanField(default=False)


class JoinSerializer(serializers.Serializer):
    answers = serializers.DictField(child=serializers.CharField(allow_blank=True, max_length=10000), required=False, validators=[MaxItemsValidator(200)])
    photo_object_key = serializers.CharField(max_length=300, required=False, allow_blank=True)
    photo_consent = serializers.BooleanField(default=False)


class PublicProgrammeSerializer(serializers.ModelSerializer):
    organization_name = serializers.CharField(source="organization.name")
    questions = serializers.SerializerMethodField()

    class Meta:
        model = IdProgramme
        fields = ("name", "slug", "description", "organization_name", "photo_mode", "requires_approval",
                  "registration_open", "questions")
        read_only_fields = fields

    def get_questions(self, obj) -> list:
        from .prefill import allowed
        return [{**{key: question[key] for key in ("key", "label", "type", "required", "options")},
                 "prefill": allowed(question.get("saved_details_key", ""))} for question in obj.form_schema or ()]

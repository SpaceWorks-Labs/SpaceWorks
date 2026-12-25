from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.translation import gettext
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.data_export.models import DataExportJob

from .models_import_job import ImportIdentityDecision, TenantImportJob
from .models_protocol import DisclosureClosureApproval, MigrationPairing
from .serializers_source_freeze import SourceFreezeSerializer
from apps.core.input_bounds import MaxItemsValidator, bounded_json_dict


class TypedErrorSerializer(serializers.Serializer):
    detail = serializers.CharField()
    code = serializers.CharField()


class FieldValidationErrorSerializer(serializers.Serializer):
    """DRF's field-keyed boundary errors; deliberately not the typed service shape."""

    non_field_errors = serializers.ListField(
        child=serializers.CharField(), required=False
    )
    digest = serializers.ListField(child=serializers.CharField(), required=False)
    decisions = serializers.ListField(child=serializers.CharField(), required=False)
    approval_id = serializers.ListField(child=serializers.CharField(), required=False)
    target_age_recipient = serializers.ListField(child=serializers.CharField(), required=False)
    archive = serializers.ListField(child=serializers.CharField(), required=False)
    archive_bytes = serializers.ListField(child=serializers.CharField(), required=False)
    source_archive_digest = serializers.ListField(child=serializers.CharField(), required=False)
    target_identity = serializers.ListField(child=serializers.CharField(), required=False)
    receipt = serializers.ListField(child=serializers.CharField(), required=False)


class ClosureIdentitySerializer(serializers.Serializer):
    id = serializers.IntegerField()
    username = serializers.CharField()
    email = serializers.EmailField(allow_blank=True)
    first_name = serializers.CharField(allow_blank=True)
    last_name = serializers.CharField(allow_blank=True)
    display_name = serializers.CharField(allow_blank=True)
    phone = serializers.CharField(allow_blank=True)
    date_joined = serializers.DateTimeField()
    account_kind = serializers.CharField(
        required=False, help_text="member (a person), platform, or staff (an inert merged shell).")
    holds_staff_roles = serializers.BooleanField(
        required=False, help_text="Import review only: the person holds staff-track roles in the archived space.")
    pii_masked = serializers.BooleanField(read_only=True, required=False)

    def to_representation(self, instance):
        """Mask email, phone and name for a superadmin with no PII window (#114).

        The closure digest is computed from the real values and never from this output,
        so approving a masked closure still binds the exact identities it names.
        """
        data = super().to_representation(instance)
        request = self.context.get("request")
        from apps.accounts.pii_presentation import ACCOUNT_PII_FIELDS, mask_data, pii_visible
        if request is not None and not pii_visible(
            request.user, self.context.get("makerspace_id"), subject=instance["id"]
        ) and mask_data(data, ACCOUNT_PII_FIELDS):
            data["pii_masked"] = True
        return data


class PendingClosureSerializer(serializers.Serializer):
    digest = serializers.CharField(max_length=64)
    identities = ClosureIdentitySerializer(many=True)


class IdentityDisclosureDecisionSerializer(serializers.Serializer):
    user_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)
    approved = serializers.BooleanField()


class ClosureApprovalCreateSerializer(serializers.Serializer):
    digest = serializers.CharField(min_length=64, max_length=64)
    decisions = IdentityDisclosureDecisionSerializer(many=True, max_length=20000)

    def validate_decisions(self, values):
        ids = [item["user_id"] for item in values]
        if len(ids) != len(set(ids)):
            raise serializers.ValidationError(gettext("Each closure identity may appear only once."))
        return values


class ClosureApprovalSerializer(serializers.ModelSerializer):
    identity_count = serializers.SerializerMethodField()
    approved_count = serializers.SerializerMethodField()

    class Meta:
        model = DisclosureClosureApproval
        fields = (
            "id", "closure_digest", "identity_count", "approved_count",
            "approved_at", "revoked_at",
        )

    def get_identity_count(self, obj) -> int:
        return len(obj.identity_ids)

    def get_approved_count(self, obj) -> int:
        return len(obj.approved_identity_ids)


class MigrationExportCreateSerializer(serializers.Serializer):
    approval_id = serializers.UUIDField()
    target_age_recipient = serializers.CharField(max_length=256, write_only=True)


class MigrationExportJobSerializer(SourceFreezeSerializer, serializers.ModelSerializer):
    source_retention_notice = serializers.SerializerMethodField()
    closure_digest = serializers.CharField(source="migration_export.closure_digest")
    format_version = serializers.IntegerField(source="migration_export.format_version")
    archive_digest = serializers.CharField(source="migration_export.archive_digest")

    class Meta:
        model = DataExportJob
        fields = (
            "id", "status", "failure_code", "failure_detail", "manifest",
            "closure_digest", "archive_digest", "format_version",
            "source_retention_notice", "source_freeze", "source_freeze_seconds_left",
            "created_at", "started_at", "completed_at", "expires_at",
        )

    def get_source_retention_notice(self, obj) -> str:
        return (
            "Migration does not delete the source tenant. Cutover archives it through "
            "the two-key receipt flow, and archives are outside the purge guarantee."
        )


class ImportCreateSerializer(serializers.Serializer):
    archive = serializers.FileField(write_only=True, max_length=255)
    source_archive_digest = serializers.RegexField(r"^[0-9a-f]{64}$")

    def validate_archive(self, value):
        if value.size <= 0:
            raise serializers.ValidationError(gettext("The encrypted archive is empty."))
        return value


class ImportJobSerializer(serializers.ModelSerializer):
    identity_count = serializers.SerializerMethodField()
    source_retention_notice = serializers.SerializerMethodField()
    target_lifecycle_state = serializers.SerializerMethodField()

    class Meta:
        model = TenantImportJob
        fields = (
            "id", "source_archive_digest", "source_makerspace_id",
            "source_makerspace_slug", "source_makerspace_name",
            "source_deployment_id", "storage_mode", "status", "identity_count",
            "target_lifecycle_state",
            "source_deployment_identity",
            "aggregate_outcome", "failure_code", "failure_detail", "created_at",
            "updated_at", "expires_at", "terminal_at", "scrubbed_at",
            "source_retention_notice",
            "upload_total_bytes", "upload_received_bytes",
        )
        read_only_fields = ("upload_total_bytes", "upload_received_bytes")

    def get_identity_count(self, obj) -> int:
        return obj.identity_decisions.count()

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_target_lifecycle_state(self, obj):
        target = obj.target_makerspace
        return target.lifecycle_state if target is not None else None

    def get_source_retention_notice(self, obj) -> str:
        return (
            "Migration does not delete the source tenant. Cutover archives it, and "
            "archives are outside the purge guarantee."
        )


class ImportIdentityDecisionSerializer(serializers.Serializer):
    source_user_id = serializers.CharField(max_length=255)
    identity_resolution = serializers.ChoiceField(
        choices=ImportIdentityDecision.IdentityResolution.choices
    )
    membership_disposition = serializers.ChoiceField(
        choices=ImportIdentityDecision.MembershipDisposition.choices
    )
    target_user_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)
    grant_staff_roles = serializers.BooleanField(
        required=False, default=False,
        help_text="link_existing only: keep the person's staff-track roles ACTIVE. Without it a "
                  "linked person's staff roles arrive revoked (audited tenant_migration.staff_roles_granted).",
    )

    def validate(self, attrs):
        target = attrs.get("target_user_id")
        linked = attrs["identity_resolution"] == "link_existing"
        if linked != (target is not None):
            raise serializers.ValidationError(
                {"target_user_id": gettext("Required only for link_existing decisions.")}
            )
        if attrs.get("grant_staff_roles") and not linked:
            raise serializers.ValidationError(
                {"grant_staff_roles": gettext("Only a linked person's staff roles take an explicit grant.")}
            )
        return attrs


class ImportDecisionListSerializer(serializers.Serializer):
    decisions = ImportIdentityDecisionSerializer(many=True, max_length=20000)

    def validate_decisions(self, values):
        source_ids = [item["source_user_id"] for item in values]
        targets = [item["target_user_id"] for item in values if item.get("target_user_id")]
        if len(source_ids) != len(set(source_ids)):
            raise serializers.ValidationError(gettext("Each source identity may appear only once."))
        if len(targets) != len(set(targets)):
            raise serializers.ValidationError(gettext("A target account may be linked only once."))
        from apps.accounts.models import User

        existing = set(User.objects.filter(pk__in=targets).values_list("pk", flat=True))
        if existing != set(targets):
            raise serializers.ValidationError(gettext("A linked target account does not exist."))
        return values


class ImportRunSerializer(serializers.Serializer):
    target_identity = serializers.DictField(required=False, default=dict, child=serializers.JSONField(allow_null=True, validators=[MaxItemsValidator(50000)]), validators=[MaxItemsValidator(50)])

    def validate_target_identity(self, value):
        from .target_creation import validate_target_identity

        try:
            return validate_target_identity(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages, code=exc.code) from exc


class DeletedRecordReferenceSerializer(serializers.Serializer):
    """How many deleted records of one kind the rows of another kind still named."""

    record = serializers.CharField()
    deleted_record = serializers.CharField()
    count = serializers.IntegerField(min_value=1)


class VerificationReportSerializer(serializers.Serializer):
    format_version = serializers.IntegerField()
    target_makerspace_id = serializers.IntegerField()
    unresolved_audit_meta_ids = serializers.IntegerField(required=False, min_value=0)
    deleted_record_references = DeletedRecordReferenceSerializer(many=True, required=False)
    imported = serializers.DictField()
    resolved = serializers.DictField()
    dropped = serializers.DictField()
    identities_linked = serializers.IntegerField()
    identities_created = serializers.IntegerField()
    external_references_created = serializers.IntegerField()


class PairingCreateSerializer(serializers.Serializer):
    migration_id = serializers.UUIDField()
    source_tenant_id = serializers.CharField(max_length=64)
    archive_digest = serializers.RegexField(r"^[0-9a-f]{64}$")
    source = serializers.DictField(child=serializers.JSONField(allow_null=True, validators=[MaxItemsValidator(50000)]), validators=[MaxItemsValidator(50)])
    target = serializers.DictField(child=serializers.JSONField(allow_null=True, validators=[MaxItemsValidator(50000)]), validators=[MaxItemsValidator(50)])


class ReceiptEnvelopeSerializer(serializers.Serializer):
    payload = bounded_json_dict(500)
    signer_fingerprint = serializers.CharField(max_length=64)
    signature = serializers.CharField(max_length=88)


class CutoverReceiptRequestSerializer(serializers.Serializer):
    receipt = ReceiptEnvelopeSerializer()


class PairingSerializer(serializers.ModelSerializer):
    abort_signed = serializers.BooleanField(read_only=True)  # these three: import_expiry.with_abort_state
    activated_here = serializers.BooleanField(read_only=True)
    target_here = serializers.BooleanField(read_only=True)

    class Meta:
        model = MigrationPairing
        fields = (
            "id", "migration_id", "source_tenant_id", "archive_digest",
            "source_deployment_id", "source_fingerprint", "target_deployment_id",
            "target_fingerprint", "approved_at", "abort_signed", "activated_here", "target_here",
        )


class CutoverOutcomeSerializer(serializers.Serializer):
    message = serializers.CharField()
    receipt = ReceiptEnvelopeSerializer(required=False)


class DeploymentIdentitySerializer(serializers.Serializer):
    algorithm = serializers.CharField()
    deployment_id = serializers.CharField()
    public_key = serializers.CharField()
    fingerprint = serializers.CharField()
    age_recipient = serializers.CharField()

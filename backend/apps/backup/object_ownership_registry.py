"""Typed object-reference surfaces for Lane E compound archives."""

from dataclasses import dataclass
from enum import StrEnum

from django.apps import apps
from django.conf import settings

from apps.backup.archive_objects import OBJECT_FIELD_NAMES
from apps.backup.build_errors import BackupBuildError


class BucketRule(StrEnum):
    PRIVATE = "private"
    PUBLIC_IMAGE = "public_image"
    FROM_ROW = "from_row"


class ReferencePolicy(StrEnum):
    CANONICAL = "canonical"
    COORDINATION_ONLY = "coordination_only"
    PACKAGE_MAIN_COORDINATION = "package_main_coordination"


@dataclass(frozen=True)
class FieldObjectRule:
    model_label: str
    field_name: str
    bucket: BucketRule
    policy: ReferencePolicy = ReferencePolicy.CANONICAL
    coordination_path: str | None = None
    coordination_reason: str = ""
    retention_aware: bool = False
    # FROM_ROW normally stores a logical bucket_kind. Some cleanup receipts
    # instead pin the physical bucket name separately for each key.
    bucket_name_field: str | None = None

    def bucket_filter(self, kind):
        if self.bucket_name_field:
            names = {BucketRule.PRIVATE: settings.AWS_STORAGE_BUCKET_NAME,
                     BucketRule.PUBLIC_IMAGE: settings.PUBLIC_IMAGE_BUCKET}
            return {self.bucket_name_field: names[kind]}
        return {"bucket_kind": kind}

    def bucket_for(self, row):
        if self.bucket != BucketRule.FROM_ROW:
            return self.bucket
        if not self.bucket_name_field:
            return row["bucket_kind"]
        matches = [kind for kind in (BucketRule.PRIVATE, BucketRule.PUBLIC_IMAGE)
                   if row[self.bucket_name_field] == self.bucket_filter(kind)[self.bucket_name_field]]
        if len(matches) != 1:
            raise BackupBuildError("An object reference has an unsupported or ambiguous physical bucket.")
        return matches[0]


# Literal, field-specific declarations are intentional. The equality guard below
# makes adding an object-bearing concrete field a preflight failure.
FIELD_OBJECT_RULES = (
    # Deployment-local quota and cleanup debt, never portable upload authority.
    # Original and normalized finals share final_bucket; staging may be separate.
    FieldObjectRule("makerspaces.StorageQuotaReservation", "object_key", BucketRule.FROM_ROW,
                    ReferencePolicy.COORDINATION_ONLY, coordination_path="makerspace_id",
                    coordination_reason="staged_object_quota_cleanup_debt", bucket_name_field="final_bucket"),
    FieldObjectRule("makerspaces.StorageQuotaReservation", "final_key", BucketRule.FROM_ROW,
                    ReferencePolicy.COORDINATION_ONLY, coordination_path="makerspace_id",
                    coordination_reason="staged_object_quota_cleanup_debt", bucket_name_field="final_bucket"),
    FieldObjectRule("makerspaces.StorageQuotaReservation", "staging_key", BucketRule.FROM_ROW,
                    ReferencePolicy.COORDINATION_ONLY, coordination_path="makerspace_id",
                    coordination_reason="staged_object_quota_cleanup_debt", bucket_name_field="bucket"),
    FieldObjectRule("makerspaces.TenantPurgeObjectReceipt", "object_key", BucketRule.FROM_ROW,
                    ReferencePolicy.COORDINATION_ONLY, coordination_path="source_makerspace_id_snapshot",
                    coordination_reason="tenant_purge_deletion_journal", bucket_name_field="bucket"),
    FieldObjectRule("accounts.AccountPurgeObject", "object_key", BucketRule.PUBLIC_IMAGE,
                    ReferencePolicy.COORDINATION_ONLY,
                    coordination_path="makerspace_id",
                    coordination_reason="account_erasure_journal"),
    FieldObjectRule("backup.ManagedStagedObject", "object_key", BucketRule.PRIVATE,
                    ReferencePolicy.COORDINATION_ONLY,
                    coordination_reason="private_ephemeral_ciphertext_lineage"),
    FieldObjectRule("events.BadgePrintCleanupReceipt", "object_key", BucketRule.PRIVATE,
                    ReferencePolicy.COORDINATION_ONLY, coordination_reason="permanent_event_print_custody"),
    FieldObjectRule("events.EventAssetObligation", "object_key", BucketRule.PRIVATE,
                    ReferencePolicy.COORDINATION_ONLY, coordination_reason="permanent_event_asset_custody"),
    FieldObjectRule("events.EventAssetObligation", "staging_key", BucketRule.PRIVATE,
                    ReferencePolicy.COORDINATION_ONLY, coordination_reason="permanent_event_asset_custody"),
    FieldObjectRule("events.EventAssetObligation", "verification_key", BucketRule.PRIVATE,
                    ReferencePolicy.COORDINATION_ONLY, coordination_reason="permanent_event_asset_custody"),
    FieldObjectRule("tenant_migration.TenantImportObject", "staging_key", BucketRule.FROM_ROW,
                    ReferencePolicy.COORDINATION_ONLY, coordination_reason="target_import_staging"),
    FieldObjectRule("accounts.MemberSavedAsset", "object_key", BucketRule.PRIVATE, retention_aware=True),
    FieldObjectRule("accounts.MemberSavedAsset", "staging_key", BucketRule.PRIVATE,
                    ReferencePolicy.COORDINATION_ONLY, coordination_reason="account_upload_staging"),
    FieldObjectRule("accounts.MemberSavedAsset", "verification_key", BucketRule.PRIVATE,
                    ReferencePolicy.COORDINATION_ONLY, coordination_reason="account_upload_verification"),
    FieldObjectRule("accounts.AccountSavedDetailsExportJob", "object_key", BucketRule.PRIVATE,
                    ReferencePolicy.COORDINATION_ONLY, coordination_reason="account_export_coordination"),
    FieldObjectRule("events.EventCertificateLibraryArtwork", "object_key", BucketRule.PRIVATE),
    # Adapter photo/recording artifacts are short-lived private media (the row stays as a `purged` marker once the
    # bytes expire): coordination only, never captured as backup bytes.
    FieldObjectRule("devices.AdapterArtifact", "object_key", BucketRule.PRIVATE,
                    ReferencePolicy.COORDINATION_ONLY, coordination_path="makerspace_id",
                    coordination_reason="adapter_artifact_ephemeral_media"),
    FieldObjectRule("events.BadgePrintJob", "object_key", BucketRule.PRIVATE,
                    ReferencePolicy.COORDINATION_ONLY, coordination_path="event__makerspace_id",
                    coordination_reason="event_print_coordination"),
    FieldObjectRule("events.BadgePrintResource", "object_key", BucketRule.PRIVATE,
                    ReferencePolicy.COORDINATION_ONLY, coordination_path="job__event__makerspace_id",
                    coordination_reason="event_print_resource_coordination"),
    FieldObjectRule("events.SubmissionAsset", "staging_key", BucketRule.PRIVATE,
                    ReferencePolicy.COORDINATION_ONLY, coordination_path="event__makerspace_id",
                    coordination_reason="event_upload_staging"),
    FieldObjectRule("events.SubmissionAsset", "verification_key", BucketRule.PRIVATE,
                    ReferencePolicy.COORDINATION_ONLY, coordination_path="event__makerspace_id",
                    coordination_reason="event_upload_verification"),
    FieldObjectRule("events.HackathonParticipantAsset", "staging_key", BucketRule.PRIVATE,
                    ReferencePolicy.COORDINATION_ONLY, coordination_path="event__makerspace_id",
                    coordination_reason="event_resume_staging"),
    FieldObjectRule("events.HackathonParticipantAsset", "verification_key", BucketRule.PRIVATE,
                    ReferencePolicy.COORDINATION_ONLY, coordination_path="event__makerspace_id",
                    coordination_reason="event_resume_verification"),
    FieldObjectRule("payments.PaymentDocument", "branding_logo_key", BucketRule.PRIVATE),
    FieldObjectRule("bookings.BookingResourcePageAsset", "object_key", BucketRule.PRIVATE),
    FieldObjectRule("events.EventPageAsset", "object_key", BucketRule.PRIVATE),
    FieldObjectRule("makerspaces.MakerspacePublicPageAsset", "object_key", BucketRule.PRIVATE),
    FieldObjectRule("organizations.OrganizationPublicPageAsset", "object_key", BucketRule.PRIVATE),
    FieldObjectRule("makerspaces.PublicPageObjectCleanup", "object_key", BucketRule.PRIVATE,
                    ReferencePolicy.COORDINATION_ONLY, coordination_reason="public_page_cleanup"),
    FieldObjectRule("backup.BackupArchive", "object_key", BucketRule.PRIVATE,
                    ReferencePolicy.COORDINATION_ONLY,
                    coordination_path="makerspace_id",
                    coordination_reason="recursive_archive_reference"),
    FieldObjectRule("backup.RestoreRollbackObject", "copy_key", BucketRule.FROM_ROW,
                    coordination_path="makerspace_id",
                    coordination_reason="restore_rollback_coordination"),
    FieldObjectRule("tenant_migration.TenantDumpCapture", "object_key",
                    BucketRule.PRIVATE, ReferencePolicy.COORDINATION_ONLY,
                    coordination_path="makerspace_id",
                    coordination_reason="recursive_tenant_exit_artifact"),
    FieldObjectRule("bookings.BookableSpace", "image_key", BucketRule.PUBLIC_IMAGE),
    FieldObjectRule("bookings.BookableSpacePhoto", "object_key", BucketRule.PUBLIC_IMAGE),
    FieldObjectRule("data_export.DataExportJob", "object_key", BucketRule.PRIVATE,
                    coordination_path="makerspace_id",
                    coordination_reason="data_export_coordination"),
    FieldObjectRule("events.Event", "image_key", BucketRule.PUBLIC_IMAGE),
    FieldObjectRule("events.EventSeries", "image_key", BucketRule.PUBLIC_IMAGE),
    FieldObjectRule("events.EventAttendanceCertificate", "object_key", BucketRule.PRIVATE),
    FieldObjectRule("events.EventCertificateArtwork", "object_key", BucketRule.PRIVATE),
    FieldObjectRule("events.SubmissionAsset", "object_key", BucketRule.PRIVATE, retention_aware=True),
    FieldObjectRule("events.HackathonParticipantAsset", "object_key", BucketRule.PRIVATE, retention_aware=True),
    # retention_aware: phase 9 may expire these bytes while the row survives, so capture
    # must tolerate a missing object rather than treat it as corruption.
    FieldObjectRule(
        "evidence.EvidencePhoto",
        "object_key",
        BucketRule.PRIVATE,
        retention_aware=True,
    ),
    # A cleaned upload's permanent receipt names the key reconciliation keeps deleting.
    # It is an active deletion locator, never archive content.
    FieldObjectRule("evidence.EvidenceAbandonedUploadReceipt", "object_key",
                    BucketRule.PRIVATE, ReferencePolicy.COORDINATION_ONLY,
                    coordination_path="source_makerspace_id_snapshot",
                    coordination_reason="abandoned_upload_receipt"),
    FieldObjectRule("inventory.InventoryProduct", "image_key", BucketRule.PUBLIC_IMAGE),
    FieldObjectRule("machines.Machine", "image_key", BucketRule.PUBLIC_IMAGE),
    FieldObjectRule("machines.MachineDocument", "object_key", BucketRule.PRIVATE),
    FieldObjectRule("machines.MachineTypeDocument", "object_key", BucketRule.PRIVATE),
    FieldObjectRule("machines.ServiceRequestFile", "object_key", BucketRule.PRIVATE),
    FieldObjectRule("maintenance.MaintenanceLogDocument", "object_key", BucketRule.PRIVATE),
    # L16: a private repair photo (staging-key presign, promoted once on attach).
    FieldObjectRule("maintenance.IssuePhoto", "object_key", BucketRule.PRIVATE),
    FieldObjectRule("makerspaces.Makerspace", "cover_image_key", BucketRule.PUBLIC_IMAGE),
    FieldObjectRule("makerspaces.Makerspace", "logo_key", BucketRule.PUBLIC_IMAGE),
    FieldObjectRule("makerspaces.MemberProfile", "avatar_key", BucketRule.PUBLIC_IMAGE),
    # Decision 305: account-level profile images. The rows are omitted from every space archive, so the
    # objects are coordination (account custody), never archive content.
    FieldObjectRule("makerspaces.AccountProfile", "avatar_key", BucketRule.PUBLIC_IMAGE,
                    ReferencePolicy.COORDINATION_ONLY, coordination_reason="account_level_profile_image"),
    FieldObjectRule("makerspaces.AccountProject", "image_key", BucketRule.PUBLIC_IMAGE,
                    ReferencePolicy.COORDINATION_ONLY, coordination_reason="account_level_profile_image"),
    FieldObjectRule("makerspaces.ProjectImage", "image_key", BucketRule.PUBLIC_IMAGE,
                    ReferencePolicy.COORDINATION_ONLY, coordination_reason="account_level_profile_image"),
    # JOIN-D: the account-level profile photo is a face in the private bucket under `account/<user_id>/profile/`.
    # The row is omitted from every space archive, so the object is coordination (account custody), never content.
    FieldObjectRule("accounts.AccountProfilePhoto", "object_key", BucketRule.PRIVATE,
                    ReferencePolicy.COORDINATION_ONLY, coordination_reason="account_level_profile_photo"),
    # A member card photo is a face: private bucket, short-lived signed reads only.
    FieldObjectRule("makerspaces.MemberCard", "photo_object_key", BucketRule.PRIVATE),
    # Decisions 989/990: an application-form file is a private identity or supporting document (private bucket, signed
    # reads) that travels in space backups and tenant dumps like a card photo. Every row has a final object.
    FieldObjectRule("makerspaces.MembershipApplicationFile", "object_key", BucketRule.PRIVATE),
    FieldObjectRule("makerspaces.MemberProject", "image_key", BucketRule.PUBLIC_IMAGE),
    # A delivered report file: private bucket, blanked once its signed link has expired.
    # The row is omitted telemetry, so the object is coordination, never archive content.
    FieldObjectRule("operations.ReportDelivery", "object_key", BucketRule.PRIVATE,
                    ReferencePolicy.COORDINATION_ONLY,
                    coordination_path="schedule__makerspace_id",
                    coordination_reason="report_delivery_coordination"),
    FieldObjectRule("operations.ReportExportJob", "object_key", BucketRule.PRIVATE,
                    ReferencePolicy.COORDINATION_ONLY, coordination_path="makerspace_id",
                    coordination_reason="temporary_report_export"),
    FieldObjectRule("operations.ReportFileCleanup", "object_key", BucketRule.PRIVATE,
                    ReferencePolicy.COORDINATION_ONLY, coordination_path="source_makerspace_id",
                    coordination_reason="report_file_deletion_journal"),
    FieldObjectRule("organizations.Organization", "logo_key", BucketRule.PUBLIC_IMAGE),
    FieldObjectRule("procurement.ToBuyReceipt", "object_key", BucketRule.PRIVATE),
    FieldObjectRule("warranty.WarrantyDocument", "object_key", BucketRule.PRIVATE),
)

from .object_ownership_reimbursements import field_object_rules as _reimbursement_rules
FIELD_OBJECT_RULES += _reimbursement_rules(FieldObjectRule, BucketRule, ReferencePolicy)
from .object_ownership_l3 import field_object_rules as _l3_rules  # noqa: E402
FIELD_OBJECT_RULES += _l3_rules(FieldObjectRule, BucketRule, ReferencePolicy)
# Release 2 L18: a sponsor's public logo (the sponsor wall).
FIELD_OBJECT_RULES += (FieldObjectRule("payments.Sponsor", "logo_key", BucketRule.PUBLIC_IMAGE),)
# Release 2 L22: a shop product's public image.
FIELD_OBJECT_RULES += (FieldObjectRule("shop.ShopProduct", "image_key", BucketRule.PUBLIC_IMAGE),)

# Private object locators in immutable audit history. The value is the owning module.
AUDIT_META_OBJECT_MODULES = {
    "machine.document_added": "machines",
    "machine.document_removed": "machines",
    "procurement.receipt_removed": "procurement",
    "procurement.receipt_delete_failed": "procurement",
    "tenant_migration.tenant_dump_artifact_cleanup_required": "",
    "warranty.document_delete_failed": "",
}


def validate_object_reference_registry():
    from .object_reference_retention import adapter_for
    for rule in FIELD_OBJECT_RULES:
        adapter_for(rule)
    actual = {
        (model._meta.label, field.name)
        for model in apps.get_models()
        for field in model._meta.concrete_fields
        if field.name in OBJECT_FIELD_NAMES
    }
    declared = {(rule.model_label, rule.field_name) for rule in FIELD_OBJECT_RULES}
    if actual != declared:
        raise BackupBuildError(
            "Lane E object-reference field registry drift: "
            f"unclassified={sorted(actual - declared)}, absent={sorted(declared - actual)}."
        )
    return FIELD_OBJECT_RULES

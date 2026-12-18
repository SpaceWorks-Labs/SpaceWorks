from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, transaction
from django.db.models import Exists, Q, Sum
from rest_framework.exceptions import NotFound

from apps.core.lock_order import lock_makerspace_rows
from apps.audit import services as audit
from apps.backup.models import DeploymentRecoveryState, RestoreRollbackObject
from apps.bookings.models import BookableSpace, BookingResourcePageAsset
from apps.data_export import storage as export_storage
from apps.data_export.models import DataExportJob
from apps.events.models import Event, EventAttendanceCertificate, EventCertificateArtwork, EventPageAsset, EventSeries
from apps.evidence import storage as evidence_storage
from apps.evidence.models import EvidenceObjectRetentionState, EvidencePhoto
from apps.inventory import public_image_storage
from apps.inventory.models import InventoryProduct
from apps.machines import storage as machine_storage
from apps.machines.models import Machine, MachineDocument, MachineTypeDocument, ServiceRequestFile
from apps.maintenance import storage as maintenance_storage
from apps.maintenance.models import MaintenanceLogDocument
from apps.makerspaces.models import MemberCard, MemberProfile, MemberProject, MembershipApplicationFile
from apps.makerspaces.models_public_pages import MakerspacePublicPageAsset
from apps.makerspaces.servability import servable_queryset
from apps.makerspaces.storage_events_programme import accounted_bytes, accounted_print_bytes
from apps.procurement import storage as procurement_storage
from apps.procurement.models import ToBuyReceipt
from apps.warranty import storage as warranty_storage
from apps.warranty.models import WarrantyDocument
from apps.accounts.models_account_purge import AccountPurgeObject
from apps.tenant_migration.gate_errors import SourceMigrationGateError
from apps.tenant_migration.gate_runtime import assert_write_allowed


class StorageReadError(Exception):
    pass


class StorageRecomputeRefused(Exception):
    pass


class Command(BaseCommand):
    help = "Recompute per-makerspace managed object-storage usage from canonical records."

    def add_arguments(self, parser):
        parser.add_argument("makerspace", nargs="?", help="Optional makerspace slug or numeric ID.")
        parser.add_argument("--actor", help="Username of the platform superadmin performing reconciliation.")

    def handle(self, *args, **options):
        selector = options["makerspace"]
        actor = self._operator(options["actor"])
        makerspaces = servable_queryset()
        if selector:
            lookup = Q(slug=selector)
            if selector.isdigit():
                lookup |= Q(pk=int(selector))
            makerspaces = makerspaces.filter(lookup)
            if not makerspaces.exists():
                raise CommandError(f"Makerspace {selector!r} was not found.")
        if sum(not self._recompute(makerspace, actor=actor) for makerspace in makerspaces.order_by("pk")):
            raise CommandError("Storage recompute incomplete: one or more makerspaces were skipped.")

    @staticmethod
    def _operator(username):
        if username is None:
            return None
        from apps.accounts.models import User
        from apps.accounts.platform_authority import is_platform_superadmin

        actor = User.objects.filter(username=username).first()
        if not is_platform_superadmin(actor):
            raise CommandError("The reconciliation actor must be an active platform superadmin.")
        return actor

    def _recompute(self, makerspace, *, actor=None):
        try:
            return self._recompute_locked(makerspace, actor=actor)
        except (NotFound, SourceMigrationGateError, StorageRecomputeRefused) as exc:
            self.stdout.write(self.style.WARNING(f"{makerspace.slug}: reconciliation refused ({exc})."))
            return False
        except DatabaseError as exc:
            raise CommandError("Storage reconciliation outcome uncertain; fresh rescan required.") from exc

    @transaction.atomic
    def _recompute_locked(self, makerspace, *, actor):
        assert_write_allowed(makerspace.pk)
        eligible = servable_queryset().filter(pk=makerspace.pk)
        recovery_ready = DeploymentRecoveryState.objects.filter(pk=1, mode=DeploymentRecoveryState.Mode.NORMAL)
        makerspace = lock_makerspace_rows((makerspace.pk,), role="write", rows=eligible).first()
        if makerspace is None or not recovery_ready.exists():
            raise StorageRecomputeRefused("tenant or recovery state changed")
        if EvidenceObjectRetentionState.objects.filter(
            evidence__makerspace=makerspace,
            status=EvidenceObjectRetentionState.Status.CLEANING,
        ).exists():
            # Bytes may be half-deleted; the cleanup completion settles quota once.
            self.stdout.write(self.style.WARNING(
                f"{makerspace.slug}: usage left unchanged while abandoned-upload cleanup is in progress."
            ))
            return False
        try:
            values = {
                "event_asset_obligations": accounted_bytes(makerspace),
                "event_print_obligations": accounted_print_bytes(makerspace),
                "evidence": self._sum(
                    EvidencePhoto.objects.filter(makerspace=makerspace)
                    .exclude(object_key__in=self._pending_upload_keys(makerspace))
                    .exclude(
                        object_retention_state__status=
                        EvidenceObjectRetentionState.Status.EXPIRED
                    )
                    .values_list("object_key", "size_bytes"),
                    evidence_storage.object_size,
                    True,
                ),
                "print_files": self._sum(ServiceRequestFile.objects.filter(makerspace=makerspace).exclude(
                    object_key__in=self._pending_upload_keys(makerspace)).values_list("object_key", "size_bytes"), machine_storage.object_size, True),
                "public_images": self._sum(((key, None) for key in self._public_image_keys(makerspace)), public_image_storage.object_size),
                # Retained rows own the charge until confirmed removal commits.
                # An absent HEAD cannot prove all versions were deleted.
                "machine_documents": sum(MachineDocument.objects.filter(
                    machine__makerspace=makerspace,
                ).values_list("size_bytes", flat=True)),
                "machine_type_documents": sum(MachineTypeDocument.objects.filter(
                    makerspace=makerspace,
                ).values_list("size_bytes", flat=True)),
                "warranty_documents": self._sum(((key, None) for key in WarrantyDocument.objects.filter(warranty__makerspace=makerspace).values_list("object_key", flat=True)), warranty_storage.object_size),
                "procurement_receipts": self._sum(((key, None) for key in ToBuyReceipt.objects.filter(to_buy_item__makerspace=makerspace).values_list("object_key", flat=True)), procurement_storage.object_size),
                # Charged on upload by `maintenance/services_documents.py` and collected by
                # both the makerspace purge and the `maintenance` module purge plan, but
                # absent here -- so this command, which is the AUTHORITATIVE reconciler,
                # wrote a total omitting every maintenance document and silently lowered a
                # space's recorded usage. Reached through the log's machine; the rows carry
                # `size_bytes`, so a HEAD that cannot see the object falls back to it.
                "maintenance_documents": self._sum(MaintenanceLogDocument.objects.filter(log__machine__makerspace=makerspace).values_list("object_key", "size_bytes"), maintenance_storage.object_size, True),
                # Both charged on finalize (`member_card_storage.finalize_photo`,
                # `events/services_certificates.py`) into the private bucket and
                # collected by purge, but absent here until 2026-10-09 -- the same
                # silent under-count as the maintenance documents above.
                "member_card_photos": self._sum(MemberCard.objects.filter(makerspace=makerspace).values_list("photo_object_key", "photo_size_bytes"), evidence_storage.object_size, True),
                # A deleting row still owns the charge until the eraser confirms both keys are gone.
                "application_files": self._sum(MembershipApplicationFile.objects.filter(makerspace=makerspace, state__in=("ready", "attached")).values_list("object_key", "actual_bytes"), evidence_storage.object_size, True),
                "application_files_pending_delete": MembershipApplicationFile.objects.filter(
                    makerspace=makerspace, state=MembershipApplicationFile.State.DELETING,
                ).aggregate(total=Sum("actual_bytes", default=0))["total"],
                # Release 2 L3: design artwork and programme/event card photos (private bucket).
                **self._card_values(makerspace, evidence_storage),
                "booking_website_assets": self._sum(BookingResourcePageAsset.objects.filter(page__space__makerspace=makerspace).values_list("object_key", "size_bytes"), evidence_storage.object_size, True),
                "event_website_assets": self._sum(EventPageAsset.objects.filter(page__makerspace=makerspace).values_list("object_key", "size_bytes"), evidence_storage.object_size, True),
                "makerspace_page_assets": self._sum(MakerspacePublicPageAsset.objects.filter(page__makerspace=makerspace).values_list("object_key", "size_bytes"), evidence_storage.object_size, True),
                "pending_page_asset_cleanup": self._pending_page_assets(makerspace),
                "event_certificates": self._sum(EventAttendanceCertificate.objects.filter(event__makerspace=makerspace).values_list("object_key", "size_bytes"), evidence_storage.object_size, True),
                "event_certificate_artwork": self._sum(
                    EventCertificateArtwork.objects.filter(
                        event__makerspace=makerspace, promoted_at__isnull=False,
                    ).values_list("object_key", "size_bytes"), evidence_storage.object_size, True,
                ),
                # An unpromoted artwork row owns an upload budget, not an observed
                # final size. HEAD must never shrink a reservation after failed attach.
                "event_certificate_artwork_reservations": sum(
                    EventCertificateArtwork.objects.filter(
                        event__makerspace=makerspace, promoted_at__isnull=True,
                    ).values_list("size_bytes", flat=True)
                ),
                "data_exports": self._sum(
                    DataExportJob.objects.filter(
                        makerspace=makerspace,
                        status=DataExportJob.Status.AVAILABLE,
                    ).values_list("object_key", "accounted_size_bytes"),
                    export_storage.object_size,
                    True,
                ),
                "restore_rollback_objects": sum(
                    RestoreRollbackObject.objects.filter(makerspace=makerspace)
                    .values_list("size_bytes", flat=True)
                ),
                # Profiles transfer their quota to this journal atomically.
                # Reserve the recorded size even after bytes are deleted;
                # only the quota-release transaction ends the reservation.
                "account_purge_reservations": sum(
                    AccountPurgeObject.objects.filter(
                        makerspace=makerspace, quota_released_at__isnull=True,
                    ).values_list("size_bytes", flat=True)
                ),
            }
        except StorageReadError as exc:
            self.stdout.write(self.style.WARNING(f"{makerspace.slug}: usage left unchanged due to storage read error for {exc}."))
            return False
        # Upgrade legacy READY provenance only when this same transaction can
        # commit the authoritative counter. Retained orphan debt also counts.
        from apps.makerspaces.module_purge_collectors_devices import reconcile_artifact_charges
        values["adapter_artifacts"] = reconcile_artifact_charges(makerspace)
        total = sum(values.values())
        assert_write_allowed(makerspace.pk)
        if eligible.filter(Exists(recovery_ready)).update(storage_bytes_used=total) != 1:
            raise StorageRecomputeRefused("tenant or recovery state changed during the scan")
        audit.record(actor, "makerspace.storage_recomputed", makerspace=makerspace, target=makerspace,
                     meta={"before": {"storage_bytes_used": makerspace.storage_bytes_used},
                           "after": {"storage_bytes_used": total}, "breakdown": values})
        transaction.on_commit(lambda: self.stdout.write(self.style.SUCCESS(f"{makerspace.slug}: total={total} bytes")))
        return True

    @staticmethod
    def _pending_page_assets(makerspace):
        from apps.makerspaces.website_asset_journal import accounted_pending_bytes
        return accounted_pending_bytes(makerspace.pk)

    def _card_values(self, makerspace, storage):
        from apps.card_designs.models import CardDesignAsset
        from apps.events.models import EventIdCard
        from apps.id_programmes.models import IdProgrammeCard
        return {
            "card_design_assets": self._sum(CardDesignAsset.objects.filter(makerspace=makerspace, ready=True)
                                            .values_list("object_key", "size_bytes"), storage.object_size, True),
            "card_photos": self._sum([*IdProgrammeCard.objects.filter(makerspace=makerspace).exclude(photo_object_key="")
                                      .values_list("photo_object_key", "photo_size_bytes"),
                                      *EventIdCard.objects.filter(makerspace=makerspace).exclude(photo_object_key="")
                                      .values_list("photo_object_key", "photo_size_bytes")], storage.object_size, True),
        }

    @staticmethod
    def _pending_upload_keys(makerspace):
        from apps.makerspaces.models_storage_reservations import StorageQuotaReservation
        # Pending bytes are added by _storage, independently of this counter.
        return StorageQuotaReservation.objects.filter(makerspace=makerspace, converted=False).values("object_key")

    @staticmethod
    def _sum(rows, object_size, fallback=False):
        total = 0
        for key, recorded in rows:
            if not key:
                continue
            try:
                observed = object_size(key)
            except Exception as exc:
                raise StorageReadError(key) from exc
            total += observed if observed is not None else ((recorded or 0) if fallback else 0)
        return total

    @staticmethod
    def _public_image_keys(makerspace):
        keys = {makerspace.logo_key, makerspace.cover_image_key}
        keys.update(InventoryProduct.objects.filter(makerspace=makerspace).values_list("image_key", flat=True))
        keys.update(Machine.objects.filter(makerspace=makerspace).values_list("image_key", flat=True))
        keys.update(Event.objects.filter(makerspace=makerspace).values_list("image_key", flat=True))
        # Series banners: charged by `events/services_series_images.update_image`.
        keys.update(EventSeries.objects.filter(makerspace=makerspace).values_list("image_key", flat=True))
        # BookableSpace images are charged on upload and collected by lifecycle purge,
        # but were missing here, so the reconciler wrote a total that omitted them and
        # silently lowered a space's recorded usage. apps/bookings/storage.py is a thin
        # wrapper over public_image_storage, so these live in the same bucket.
        keys.update(BookableSpace.objects.filter(makerspace=makerspace).values_list("image_key", flat=True))
        from apps.bookings.purge_p2 import photo_keys
        keys.update(photo_keys(makerspace))
        # Release 2 L18: sponsor logos, charged on attach like every public image.
        from apps.payments.models import Sponsor
        keys.update(Sponsor.objects.filter(makerspace=makerspace).values_list("logo_key", flat=True))
        # Member avatars and project images, reached through the membership: the profile
        # carries no makerspace column, being hung off MakerspaceMembership.
        keys.update(
            MemberProfile.objects.filter(membership__makerspace=makerspace).values_list(
                "avatar_key", flat=True
            )
        )
        keys.update(
            MemberProject.objects.filter(
                profile__membership__makerspace=makerspace
            ).values_list("image_key", flat=True)
        )
        # Account-level profile images (decision 305) are charged to the space whose namespace
        # minted the key, which the key itself names: `member/<space_id>/...`.
        from apps.makerspaces.models import AccountProfile, AccountProject

        prefix = f"member/{makerspace.pk}/"
        keys.update(AccountProfile.objects.filter(avatar_key__startswith=prefix).values_list("avatar_key", flat=True))
        keys.update(AccountProject.objects.filter(image_key__startswith=prefix).values_list("image_key", flat=True))
        from apps.makerspaces.models_showcase import ProjectImage

        keys.update(ProjectImage.objects.filter(image_key__startswith=prefix).values_list("image_key", flat=True))
        return {key for key in keys if key}

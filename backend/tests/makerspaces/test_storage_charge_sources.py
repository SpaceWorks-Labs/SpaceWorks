"""Every storage charge site needs a source in `recompute_storage`, or a recompute lowers real usage."""
import re
from pathlib import Path

APPS = Path(__file__).resolve().parents[2] / "apps"
CHARGE = re.compile(r"(?<!def )\b(?:charge_upload|add_storage|charge_storage_locked)\(")
PUBLIC = "public_images"

#: charge site -> what the recompute reads for it. A new charge site is added here WITH its source.
SOURCES = {
    "admin_api/bulk_import_apply.py": ("InventoryProduct.objects",),
    "admin_api/views_inventory_images.py": ("InventoryProduct.objects",),
    "admin_api/views_machine_image.py": ("Machine.objects",),
    "admin_api/views_makerspace_images.py": ("makerspace.logo_key",),
    "backup/object_restore.py": (PUBLIC,),  # puts back bytes of rows the sources below already read
    "bookings/services_gallery.py": ("photo_keys(makerspace)",),
    "bookings/services_images.py": ("BookableSpace.objects",),
    "card_designs/assets.py": ("CardDesignAsset.objects",),
    "card_designs/cutouts.py": ("CardPhotoCutout.objects",),
    "card_designs/photos.py": ("IdProgrammeCard.objects", "EventIdCard.objects"),
    "card_designs/templates_files.py": ("CardDesignAsset.objects",),
    "data_export/services.py": ("DataExportJob.objects",),
    "devices/services_adapter_artifacts.py": ("reconcile_artifact_charges",),
    "events/certificates/clone_designs.py": ("EventCertificateArtwork.objects",),
    "events/certificates/library.py": ("EventCertificateArtwork.objects",),
    "events/certificates/library_artwork.py": ("EventCertificateLibraryArtwork.objects",),
    "events/certificates/library_capture.py": ("EventCertificateLibraryArtwork.objects",),
    "events/certificates/lifecycle.py": ("EventAttendanceCertificate.objects",),
    "events/certificates/print_claims.py": ("accounted_print_bytes",),
    "events/certificates/print_logo.py": ("accounted_print_bytes",),
    "events/certificates/print_workflow.py": ("accounted_print_bytes",),
    "events/certificates/seed_installation.py": ("EventCertificateArtwork.objects",),
    "events/services_certificate_templates.py": ("EventCertificateArtwork.objects",),
    "events/services_images.py": ("Event.objects",),
    "events/services_series_images.py": ("EventSeries.objects",),
    "evidence/finalization.py": ("EvidencePhoto.objects",),
    "inventory/admin_image_uploads.py": ("InventoryProduct.objects",),
    "machines/services.py": ("Machine.objects",),
    "machines/service_storage_attach.py": ("ServiceRequestFile.objects",),
    "machines/type_documents.py": ("MachineTypeDocument.objects",),
    "maintenance/repairs/photos.py": ("IssuePhoto.objects",),
    "maintenance/services_documents.py": ("MaintenanceLogDocument.objects",),
    "makerspaces/admin_images.py": ("makerspace.logo_key",),
    "makerspaces/application_files.py": ("MembershipApplicationFile.objects",),
    "makerspaces/claimed_copies.py": ("photo_keys(makerspace)", "BookableSpace.objects"),  # copies of a booking space
    "makerspaces/limits_usage.py": (PUBLIC,),  # `add_storage` itself
    "makerspaces/limits_uploads.py": (PUBLIC,),  # `charge_upload` itself
    "makerspaces/member_card_storage.py": ("MemberCard.objects",),
    "makerspaces/profile_images.py": ("AccountProfile.objects",),
    "makerspaces/public_page_assets.py": ("MakerspacePublicPageAsset.objects",),
    "makerspaces/resource_clone.py": ("Event.objects",),
    "makerspaces/showcase_images.py": ("ProjectImage.objects",),
    "makerspaces/website_assets.py": ("EventPageAsset.objects",),
    "makerspaces/website_asset_journal.py": ("BookingResourcePageAsset.objects", "accounted_pending_bytes"),
    "payments/donations/views_sponsor_logo.py": ("Sponsor.objects",),
    "procurement/views_receipts.py": ("ToBuyReceipt.objects",),
    "shop/views_staff_images.py": ("ShopProduct.objects",),
    "tenant_migration/event_asset_import.py": ("accounted_bytes",),
    "tenant_migration/tenant_restore_objects.py": (PUBLIC,),  # imported rows are read by the sources above
    "warranty/services.py": ("WarrantyDocument.objects",),
}


def _charge_sites():
    found = set()
    for path in APPS.rglob("*.py"):
        if "migrations" not in path.parts and CHARGE.search(path.read_text(encoding="utf-8")):
            found.add(path.relative_to(APPS).as_posix())
    return found


def test_every_charge_site_has_a_recompute_source():
    assert _charge_sites() == set(SOURCES)
    recompute = "".join((APPS / "makerspaces" / name).read_text(encoding="utf-8") for name in (
        "management/commands/recompute_storage.py", "storage_recompute_sources.py"))
    missing = {(site, needle) for site, needles in SOURCES.items() for needle in needles if needle not in recompute}
    assert not missing

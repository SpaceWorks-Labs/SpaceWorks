"""Why these functions delete stored files without asking `held_objects` (servability-r4 F1).

Asking everywhere is not better: a living imported space names its own files in its import journal, so the question
would keep every file such a space removes. It belongs where only a key is left and nobody's row to check.
"""

LOW_LEVEL = "Deletes the key it is given. Whoever chooses the key is found by the same scan and stands here with its reason."
_LOW_LEVEL = """
accounts/saved_details/storage.py::delete_keys
backup/offsite_client.py::delete_remote
backup/storage.py::delete_archive
backup/storage.py::delete_archive_prefix
bookings/storage.py::delete_object
card_designs/storage.py::delete
card_designs/storage.py::discard_staging_on_commit
data_export/storage.py::delete_object
events/certificates/print_storage.py::delete
events/staged_forms/storage.py::StageStorage.delete
events/submissions/storage_cleanup.py::delete_keys
evidence/storage.py::delete_object
evidence/storage.py::delete_object_strict
inventory/public_image_storage.py::delete_object
inventory/public_image_storage.py::release_public_image
machines/service_storage.py::delete_object
machines/service_storage.py::purge_object
machines/service_storage.py::purge_upload
machines/storage.py::delete_object
maintenance/repairs/storage.py::delete
maintenance/storage.py::delete_object
makerspaces/website_assets.py::delete_object
makerspaces/website_assets.py::release
object_storage.py::delete_all_versions
operations/report_delivery_storage.py::delete_report_object
payments/event_payouts/attachment_storage.py::FinanceStorage.delete
procurement/storage.py::delete_object
storage_capabilities/deletion.py::delete_exact_key
storage_capabilities/deletion.py::delete_owned_prefix
tenant_migration/object_storage.py::delete_object
warranty/storage.py::delete_object
"""

ONE_ROW = ("The key column is unique on the whole server, or no move copies the row, and an import never takes a key that "
           "a row or a receipt names. So the one row that names the file, or named it, is the one this function is about.")
_ONE_ROW = """
accounts/saved_details/lifecycle.py::run_object_cleanup
bookings/services_website_assets.py::delete_asset
bookings/services_website_assets.py::upload_asset
card_designs/asset_library.py::delete_asset
card_designs/org_default_home.py::_carry
data_export/signals.py::release_export_archive.release
data_export/tasks.py::_delete_or_fail
devices/services_adapter_artifacts.py::_delete_bytes
devices/services_adapter_recording.py::_purge_recording
events/certificates/print_cleanup.py::cleanup_job
events/certificates/print_custody.py::cleanup_receipt
events/staged_forms/retention.py::_cleanup_receipt
events/submissions/asset_jobs.py::AssetJob.cleanup
events/submissions/obligations.py::reconcile
events/submissions/retention_jobs.py::cleanup_asset
evidence/abandoned_upload_cleanup.py::_sweep_makerspace
evidence/abandoned_upload_reconciliation.py::_reconcile_receipt
evidence/services_retention.py::_sweep_makerspace
machines/services.py::remove_document
machines/type_documents.py::remove
maintenance/services_documents.py::delete_log_document
makerspaces/application_files_erase.py::_delete_row
makerspaces/storage_reservation_cleanup.py::cleanup_artifact
operations/cloud_quotas/receipt_storage.py::delete_receipt_keys
operations/report_delivery_retention.py::_delete_one
operations/report_delivery_retention.py::_delete_scheduled_files
operations/report_delivery_retention.py::sweep_report_files
operations/report_export_closed.py::retire_closed_export
operations/report_file_closed.py::retire_closed_file
operations/report_schedule_services.py::run_report_schedules
payments/event_payouts/cleanup.py::delete_one
procurement/signals.py::delete_to_buy_receipt_object.delete_after_commit
warranty/signals.py::delete_warranty_document_object.delete_after_commit
"""

JUST_MADE = ("Removes what the same action or job uploaded or was refused a moment ago: a staged copy, a rejected upload "
             "whose key no row uses yet, a half-written result or a storage test file.")
_JUST_MADE = """
accounts/profile_photo_storage.py::finalize
accounts/profile_photo_storage.py::_attach
makerspaces/claimed_copies.py::ClaimedCopies.cleanup
accounts/profile_photo_sweep.py::sweep_staged_profile_uploads
admin_api/tasks.py::_delete_import_upload
admin_api/views_inventory_images.py::InventoryProductImageView.put
admin_api/views_machine_image.py::MachineImageView.put
admin_api/views_makerspace_images.py::MakerspaceImageView.put
backup/managed/staging.py::cleanup
backup/offsite_client.py::probe
backup/space_restore_objects.py::restore_objects
bookings/services_images.py::cleanup_unattached_space_image
card_designs/assets.py::_attach
card_designs/cutouts.py::run
card_designs/job_outputs.py::assemble
card_designs/job_outputs.py::discard_part
card_designs/job_outputs.py::discard_parts
card_designs/photo_cleanup.py::_delete_consumed_candidate
card_designs/photo_batch_files.py::consume_file
card_designs/photos.py::finalize
card_designs/templates_files.py::_store
data_export/storage.py::delete_failed_upload
events/certificate_artwork_storage.py::cleanup_staging
events/certificate_storage.py::store_immutable_pdf
events/certificates/clone_designs.py::CleanupStorage.delete_object
events/programme/cover_finalize.py::_discard
events/programme/cover_finalize.py::convert_to_webp
evidence/finalization.py::finalize_upload
evidence/storage.py::finalize_upload
inventory/public_image_promotion.py::_discard_staging
machines/service_storage.py::cleanup_upload
machines/service_storage.py::finalize_upload
machines/storage.py::finalize_upload
machines/type_documents.py::attach
maintenance/repairs/storage.py::finalize
maintenance/storage.py::cleanup_upload
maintenance/storage.py::finalize_upload
makerspaces/application_files.py::complete
makerspaces/event_asset_work.py::perform
makerspaces/member_card_photo_review_views.py::MemberCardPhotoFromProfileView.post
makerspaces/member_card_storage.py::_finish_upload
makerspaces/member_card_storage.py::photo_upload
makerspaces/membership_join_fields.py::apply_join_photo
makerspaces/profile_image_views.py::_discard
makerspaces/public_page_assets.py::upload
makerspaces/resource_clone.py::AssetCopies.cleanup
makerspaces/showcase_images.py::_discard
makerspaces/website_assets.py::upload
payments/donations/views_sponsor_logo.py::_discard
private_uploads.py::_finalize
procurement/storage.py::finalize_upload
shop/views_staff_images.py::_reject
storage_capabilities/delivery_probes.py::probe_delivery
storage_capabilities/operation_probes.py::probe_object_lock
storage_capabilities/operation_probes.py::probe_object_operations
storage_capabilities/probes.py::probe_conditional_create
storage_capabilities/upload_probes.py::probe_upload_methods
tenant_migration/object_import.py::delete_staging_objects
tenant_migration/object_import.py::prepare_import_objects
tenant_migration/object_promotion.py::_clean_failed_promotion
tenant_migration/tenant_restore_objects.py::rollback_created_objects
warranty/storage.py::finalize_upload
"""

OWN_PICTURE = ("A living space or person removes or replaces their own picture. Its key holds their own number and a "
               "random part, and no other row can take it: every import picks a new key when one is in use.")
_OWN_PICTURE = """
accounts/account_purge_objects.py::delete_bytes
accounts/profile_photo_storage.py::_delete_detached_photo
card_designs/erasure.py::erase_card
card_designs/photos.py::attach_bytes
card_designs/photos.py::remove
makerspaces/member_card_storage.py::_release
makerspaces/profile_images.py::_release
"""

OWN_ARCHIVE = ("A backup or move file, or its staged copy. Its key holds the number of its own archive, attempt or move, "
               "no import brings such a row, and the function looks at that one row or made the file itself.")
_OWN_ARCHIVE = """
backup/archive_import.py::import_disaster_archive
backup/archive_reencrypt.py::purge_archive
backup/archive_reencrypt.py::reencrypt_archive
backup/artifact_protocol.py::upload_verify_and_promote
backup/offsite_restore.py::rehydrate_archive
backup/offsite_retention.py::_prune_if_redundant
backup/reconciliation.py::_reconcile_artifact_uploads
backup/reconciliation.py::_reconcile_pending
backup/reconciliation.py::_tombstone
backup/restore_control_records.py::rehydrate_control_record
backup/services_access.py::_purge_archive
backup/services_archive_failures.py::discard_upload_leftovers
backup/space_extract.py::_register
tenant_migration/tenant_dump_cleanup.py::cleanup_refused_tenant_dump_artifacts
tenant_migration/tenant_dump_publication.py::_delete_unpublished
tenant_migration/tenant_dump_publication.py::_discard_failed_registration
"""

NO_QUESTION = {name: reason for names, reason in (
    (_LOW_LEVEL, LOW_LEVEL), (_ONE_ROW, ONE_ROW), (_JUST_MADE, JUST_MADE), (_OWN_PICTURE, OWN_PICTURE),
    (_OWN_ARCHIVE, OWN_ARCHIVE),
) for name in names.split()} | {
    "card_designs/cutouts.py::release_deleted._release":
        "Also runs when a purge takes the row. No move or import copies a cut-out, so its random key has one row.",
    "card_designs/erasure.py::_erase_batch_files": "An uploaded photo that waits for review. No move or import copies it.",
    "card_designs/erasure.py::_erase_job_files": "Print sheets of the space's own jobs. No move or import copies them.",
    "card_designs/tasks.py::purge_expired_card_job_results":
        "Print sheets of the space's own jobs. No move or import copies them.",
    "backup/object_restore.py::_prepare_rollback": "The restore's own copy of a file, under a new key.",
    "backup/object_restore.py::rollback_objects":
        "Puts back what a restore of the whole server replaced: only the versions that this restore itself uploaded.",
    "backup/object_restore_cleanup.py::_delete_locked":
        "The restore's own copy, or the one old version it replaced. The file in use is another version.",
    "backup/object_restore_versions.py::delete_versions_newer_than_marker":
        "Only versions newer than the marker, which this restore uploaded for a file that was absent before.",
    "inventory/public_image_storage.py::release_public_image_on_commit":
        "Schedules tenant_object_callbacks.release_public_image.",
    "inventory/public_image_storage.py::delete_public_image_on_commit": "No caller. Schedules the function below.",
    "inventory/tenant_object_callbacks.py::delete_public_image": "No caller besides the function above.",
    "inventory/tenant_object_callbacks.py::release_public_image":
        "Asks public_image_key_in_use again under the lock of its living space.",
    "makerspaces/lifecycle_storage.py::_delete_storage_keys":
        "No caller: a purge writes receipts now, and purge_object_receipts asks.",
    "makerspaces/lifecycle_storage.py::_delete_public_image_keys":
        "No caller: a purge writes receipts now, and purge_object_receipts asks.",
    "makerspaces/module_purge_storage.py::_delete_private_keys":
        "A living space deletes one module: keys of its own rows, whose columns are unique, and its own restore copies.",
    "makerspaces/module_purge_storage.py::_delete_public_images_and_free_storage":
        "A living space deletes one module: its own pictures. without_account_held takes out those a person still shows.",
    "makerspaces/public_page_asset_cleanup.py::clean_object":
        "_has_asset looks at every column that can hold such a key, in all spaces, under the lock right before the delete.",
    "tenant_migration/object_import.py::rollback_import_objects": "_named_by_another_import asks for the same key.",
}

"""Explicit source-gate objects participation declarations."""

LIFECYCLE_EXEMPTIONS = {
    "apps.encryption.services.rotate_dek": (
        "DEK rotation does not join source quiescence itself: the console holds the gate (encryption/rotation_gate)."
    ),
    "apps.encryption.services.disable_dek": "DEK lifecycle is expressly excluded from source quiescence.",
    "apps.encryption.services.rewrap_dek": "DEK rotation is expressly excluded from source quiescence.",
    "apps.makerspaces.lifecycle_purge.purge": "Tenant purge is expressly excluded from source quiescence.",
    "apps.makerspaces.lifecycle_archive.archive": "Tenant archive is expressly excluded from source quiescence.",
    "apps.makerspaces.lifecycle_archive._archive_locked": "Cutover's locked tenant archive is expressly excluded.",
}


OBJECT_MUTATION_PARTICIPANTS = {
    "apps.bookings.services_gallery.presign_photo": "Called by the tenant-resolved gallery upload route behind the authenticated source-gate assertion.",
    "apps.bookings.services_images.cleanup_unattached_space_image": (
        "Failed image and gallery attachment cleanup runs only in the space image and photo routes, "
        "whose tenant write boundary the middleware holds for the whole request."
    ),
    "apps.bookings.services_images.set_space_image": "Runs inside the tenant-resolved space image route; the replaced image is released after commit.",
    "apps.bookings.services_images.remove_space_image": "Runs inside the tenant-resolved space image route; the image is released after commit.",
    "apps.inventory.public_image_promotion._discard_staging": (
        "Part of the public image finalize primitive: drops the staging copy it just promoted or refused, for the image routes and jobs declared here."
    ),
    "apps.makerspaces.resource_clone.AssetCopies.copy_image": "Runs only inside a domain clone command, which holds its tenants' boundary around the copies.",
    "apps.admin_api.bulk_import_apply._account_for_image": (
        "Runs only inside apply_import: the tenant-resolved import route, the import job under its space's gate, and the control-plane import under the unscoped writer gate."
    ),
    "apps.accounts.profile_photo_sweep.sweep_staged_profile_uploads": (
        "Account-global staging uploads older than a day; the account namespace is never part of a tenant copy."
    ),
    "apps.evidence.receipt_recovery._file_is_there": "Runs only inside recover_interrupted_expiries, which holds one space's gate at a time.",
    "apps.events.submissions.storage_cleanup.delete_keys": (
        "The guard checks that every caller holds the space's shared boundary around the call itself, or is declared here with its reason."
    ),
    "apps.bookings.services_gallery.delete_photo": "Photo removal and post-commit storage release run through the tenant-resolved gallery route.",
    "apps.makerspaces.website_assets.delete_object": "Private website rollback/replacement cleanup belongs to the tenant-resolved durable website transaction or post-commit cleanup.",
    "apps.makerspaces.website_assets.copy_object": "Called only by an authorized domain clone/COW adapter inside clone_transaction and its tenant source gate.",
    "apps.data_export.subject_services.run_subject_export": (
        "The subject task or recovery sweep holds subject_boundary through archive upload and finalization."
    ),
    "apps.data_export.services._fail_job": (
        "Tenant and personal export workers and recovery sweeps hold the source boundary. "
        "Failed-upload cleanup also takes the per-object lock."
    ),
    "apps.data_export.services.run_export_job": (
        "The export task resolves and holds the tenant gate for this lifecycle."
    ),
    "apps.evidence.finalization.finalize_upload": "Reached only through the already-declared handover, return and direct-loan entry points.",
    "apps.evidence.abandoned_upload_cleanup._sweep_makerspace": (
        "The fan-out service owns one tenant source-gate boundary at a time."
    ),
    "apps.evidence.abandoned_upload_reconciliation._reconcile_receipt": (
        "Deployment coordination: deletes only receipt-named keys and updates receipt "
        "scheduling, so it must keep running after MIGRATED_OUT and tenant purge."
    ),
    "apps.evidence.services_retention._sweep_makerspace": (
        "The fan-out service owns one tenant source-gate boundary at a time."
    ),
    "apps.events.services_images.remove_image": "Called by the tenant-resolved event image route.",
    "apps.makerspaces.member_card_storage.presign_photo": "Called only by the tenant-resolved member-card photo route.",
    "apps.makerspaces.member_card_storage._finish_upload": "Drops the staged upload after the commit; reached from the tenant-resolved member-card routes and the join and renewal apply, after `photo_upload` checked the space gate.",
    "apps.makerspaces.membership_renewal_photo.presign_photo": "Called only by the tenant-resolved member renewal photo route (own_active_membership resolves the space).",
    "apps.card_designs.font_fetch.fetch_family": (
        "Platform card-font library: writes only shared font objects and CardFont rows, never tenant data."
    ),
    "apps.makerspaces.application_files_erase._delete_row": "Reached only through the application-file erase seams: the tenant-resolved attach/resubmit routes, the hourly membership sweep and the membership purge/erasure.",
    "apps.makerspaces.member_card_storage._release": "Reached only through the member-card photo route, revoke and the membership purge.",
    "apps.events.services_images.update_image": "Called by the tenant-resolved event image route.",
    "apps.events.services_series_images.remove_image": "Called by the tenant-resolved event series image route.",
    "apps.events.services_series_images.update_image": "Called by the tenant-resolved event series image route.",
    "apps.events.services_event_details.update_event": (
        "Runs inside the tenant-resolved admin event route's transaction; it can clear "
        "image_key when an occurrence stops overriding its series template."
    ),
    "apps.hardware_requests.direct_loan_returns.validate_evidence_upload": "Runs inside the guarded direct-loan return transaction.",
    "apps.hardware_requests.handover_workflow.issue_request": "Runs inside the request route's tenant transaction.",
    "apps.hardware_requests.return_workflow.return_items": "Runs inside the request route's tenant transaction.",
    "apps.machines.public_printer_service.submit_request": "Runs inside the public-slug printer request route.",
    "apps.machines.services.attach_document": "Runs inside the model-resolved machine document route.",
    "apps.machines.services.remove_document": "Runs inside the model-resolved machine document route.",
    "apps.machines.services.remove_image": "Runs inside the model-resolved machine image route.",
    "apps.machines.services.update_image": "Runs inside the model-resolved machine image route.",
    # Release 2 L12: the one machine job flow's file staging, promotion and attachment.
    "apps.machines.job_files.stage_job_file": "Runs inside the public-slug job upload route.",
    "apps.machines.job_files.validate_job_object": "Runs inside finalize_file, under the job route's tenant transaction.",
    "apps.machines.job_files.attach_job_file": "Runs inside the public-slug job submit and the member resubmit routes.",
    "apps.machines.service_storage_attach._validated": "Runs inside finalize_file, under the request route's tenant transaction.",
    "apps.maintenance.services_documents.delete_log_document": "Runs inside the model-resolved maintenance document route.",
    "apps.maintenance.services_documents.finalize_log_document": "Runs inside the model-resolved maintenance document route.",
    "apps.makerspaces.lifecycle_storage._delete_public_image_keys": "Tenant purge is an express source-gate exclusion.",
    "apps.card_designs.templates_files._store": "Runs inside the template and artwork import routes, which resolve their tenant before storing.",
    "apps.card_designs.org_default_home._carry": "rehome asserts the write gate of the target, and of the space the pictures leave, in the same transaction.",
    "apps.devices.services_adapter_artifacts._upload": "Runs inside the adapter media routes (device or staff), which resolve their tenant first.",
    "apps.devices.services_adapter_artifacts._complete": "Runs inside the adapter media routes (device or staff), which resolve their tenant first.",
    "apps.events.programme.cover_finalize._discard": "Failed-conversion cleanup inside the tenant-resolved event and series cover routes.",
    "apps.events.services_deletion.delete_draft": "Runs inside the tenant-resolved admin event route; the cover is released after commit.",
    "apps.machines.type_documents.attach": "Runs inside the tenant-resolved machine type setup route.",
    "apps.machines.type_documents.presign": "Runs inside the tenant-resolved machine type setup route.",
    "apps.machines.type_documents.remove": "Runs inside the tenant-resolved machine type setup route.",
    "apps.makerspaces.member_card_storage._write_photo": "Reached only through the member-card photo route and the join-photo copy, both tenant-resolved.",
    "apps.makerspaces.membership_join_fields.apply_join_photo": "Runs after commit inside the tenant-resolved join and card-issue routes.",
    "apps.makerspaces.membership_join_fields.presign_join_photo": "Called by the tenant-resolved admission route.",
    "apps.makerspaces.profile_images._release": "Reached only through the authenticated member profile image route and the account purge.",
    "apps.warranty.services.finalize_document": "Runs inside the model-resolved warranty document route.",
    "apps.warranty.services.presign_document": "Runs inside the model-resolved warranty document route.",
    "apps.operations.report_delivery_storage.delete_report_object": (
        "Reached only inside run_report_schedules' skip-and-count tenant boundary, the "
        "tenant-resolved schedule delete route and the reports module purge."
    ),
    "apps.tenant_migration.tenant_dump_cleanup.cleanup_refused_tenant_dump_artifacts": (
        "Deletes only private Lane D coordination artifacts after a refused run."
    ),
    "apps.tenant_migration.tenant_dump_publication._delete_unpublished": (
        "Post-commit cleanup of a refused Lane D coordination artifact."
    ),
    "apps.tenant_migration.tenant_dump_publication._discard_failed_registration": (
        "Fail-closed cleanup of an unpublished Lane D coordination artifact."
    ),
    "apps.tenant_migration.tenant_dump_publication.register_unpublished_artifact": (
        "Offline Lane D sealing writes only a private publication-staging object."
    ),
    "apps.tenant_migration.services_export_job.run_migration_export_job": (
        "The migration export lifecycle owns source_archive_write while uploading."
    ),
    "apps.hardware_requests.replay_execute.execute": (
        "Replay Station boundary spans external finalization; live checks assert the gate in "
        "both transactions."
    ),
    "apps.hardware_requests.replay_prepare._upload_again": (
        "Called inside replay prepare's Station-resolved source-gate boundary."
    ),
    # Found by the wider guard (aud-security r3 R5): file writes and deletions behind other names.
    "apps.accounts.saved_details.lifecycle.run_object_cleanup": "Account-global saved resumes and exports, never part of a tenant copy; the durable receipt repeats after erasure.",
    "apps.card_designs.erasure.erase_card": "The account scrub and the backfill hold the tenant's write locks and transaction around it.",
    "apps.card_designs.erasure._erase_job_files": "Runs only inside erase_card, under the tenant's write locks.",
    "apps.card_designs.erasure._erase_batch_files": "Runs only inside erase_card, under the tenant's write locks.",
    "apps.card_designs.job_outputs.discard_parts": "held_for_storage holds the space's gate across the delete; both transactions assert it. No row lock is held.",
    "apps.card_designs.photo_cleanup._delete_consumed_candidate": "boundary_tenant_write checks the space's gate and holds it through the delete; no row lock is held.",
    "apps.events.certificates.print_storage.delete": "The certificate print wrapper of delete_keys: every caller needs the boundary around its own call, as delete_keys does, or is declared here.",
    "apps.events.certificates.clone_designs.CleanupStorage.delete_object": (
        "Undoes a failed event copy. clone_preparation.prepare calls it in its except, AFTER its boundaries have ended. "
        "Harmless: each key was made new for that copy and no row names it, so no move or backup can hold or miss it."
    ),
    "apps.events.certificates.clone_designs.prepare_designs": "Runs only inside clone_preparation.prepare, whose boundaries cover every space it reads or writes.",
    "apps.events.certificates.library.copy_to_event": "Runs inside the tenant-resolved certificate library route, whose boundary the middleware holds for the whole request.",
    "apps.events.certificates.library_capture.capture": "Runs inside the tenant-resolved certificate library route, whose boundary the middleware holds for the whole request.",
    "apps.events.certificates.seed_installation.install_to_event": "Runs inside the tenant-resolved certificate seed route, whose boundary the middleware holds for the whole request.",
    "apps.events.certificates.print_logo.prepare_logo": "Runs only inside print_workflow.render, in the tenant-resolved badge print route.",
    "apps.events.certificates.print_workflow.prepare_resources": "Runs only inside print_workflow.render, in the tenant-resolved badge print route.",
    "apps.events.certificates.print_workflow.render": "Runs inside the tenant-resolved badge print route, whose boundary the middleware holds for the whole request.",
    "apps.events.programme.cover_finalize.convert_to_webp": "Runs inside the tenant-resolved event and series cover routes.",
    "apps.events.submissions.storage_promotion.promote": "Writes only the locator that its asset row reserved under the space's gate; the step that marks it ready asserts the gate again.",
    "apps.makerspaces.website_assets._put": "Private website uploads belong to the tenant-resolved website route or to an event copy inside its boundaries.",
    "apps.operations.management.commands._showcase_evidence.upload_evidence": "Demo data for a development server; the command never runs beside a move.",
    "apps.operations.report_delivery_storage.store_report_object": (
        "Runs inside run_report_schedules' skip-and-count tenant boundary, or for \"Run now\" (views_report_schedules) "
        "inside the tenant boundary the middleware holds for the whole request."
    ),
    "apps.payments.event_payouts.cleanup.delete_one": (
        "Runs outside the space's gate on purpose: the permanent cleanup row names the exact files of a payout receipt that is "
        "already gone, and it must go on after MIGRATED_OUT and tenant purge. The deployment's recovery fence is checked before "
        "each file."
    ),
    "apps.tenant_migration.object_import.prepare_import_objects": "Target side of a move: writes only the staging files of its own import job.",
    "apps.tenant_migration.object_import.delete_staging_objects": "Target side of a move: deletes only the staging files of its own import job.",
    "apps.tenant_migration.object_import.rollback_import_objects": "Target side of a move: deletes only files that its own refused import wrote.",
    "apps.tenant_migration.object_promotion._clean_failed_promotion": "Target side of a move: deletes only the file that its own failed promotion wrote.",
    # INTEGRATE-2 (JOIN-D, PROFILE-SKILLS-PROJECTS): account-global objects. They live in the person's own `account/<id>/...`
    # namespace, are never part of a tenant dump, and are reached only from the account's own authenticated routes (or the
    # account purge), never from a tenant-resolved source-gate boundary.
    "apps.accounts.profile_photo_storage.presign": "Account-global profile photo: only the account's own authenticated route calls it.",
    "apps.accounts.profile_photo_storage.finalize": "Account-global profile photo: only the account's own authenticated route calls it.",
    "apps.accounts.profile_photo_storage._delete_detached_photo": (
        "Account-global profile-photo deletion runs after commit and rechecks that the exact object is detached."
    ),
    "apps.accounts.profile_photo_storage._attach": "Reached only through finalize of the account-global profile photo; drops its own staged upload after commit.",
    "apps.card_designs.wallet.prepare.prepare_pass": "Writes the job's own pass file inside boundary_tenant_write, before the issue transaction.",
    "apps.card_designs.photo_batch_prepare._store": "Reached only through prepare_chunk, inside boundary_tenant_write of the batch's space.",
    "apps.card_designs.stored_photo.store_new_photo": "Reached only through the cleanup accept and card photo replacement, each inside boundary_tenant_write.",
    "apps.makerspaces.claimed_copies.ClaimedCopies.claim": "Reached only through clone_space, inside boundary_tenant_write of the source space.",
    "apps.accounts.profile_photo_storage._write": "Reached only through finalize of the account-global profile photo.",
    "apps.makerspaces.showcase_images.vet_key": "Account project images live in the account namespace; called by the member's own project routes.",
    "apps.makerspaces.showcase_images._discard": "Releases an account project image after the member's own project route commits.",
}

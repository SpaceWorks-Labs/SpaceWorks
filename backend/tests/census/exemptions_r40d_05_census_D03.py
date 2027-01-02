"""Reviewed D03 reasons for writes new on 31 December (part 5): each names what stops two callers."""

EXEMPTIONS = {
    'apps/admin_api/api_client_settings_views.py::ApiIntegrationSettingsView._update_and_audit::save#1': (
        'bd5757402dbc260f973c6c5138a11050f82c6f3bfae137eedc576367340de2dc',
        'perform_update replaces the instance with the freshly locked space row before the serializer saves and audits.',
    ),
    'apps/admin_api/bulk_import_members_apply.py::_retire::save#1': (
        '8dbb645de88ff3da059a0aba6c3a9b541e2998bf1eb45342f5d2fdded7e8962c',
        'Runs inside apply_members under the locked membership import feature; it cancels rows from the list read in that transaction.',
    ),
    'apps/admin_api/serializers_membership_plans.py::MembershipPlanSerializer.create::create#1': (
        'e679b06600882d475e22ee1a136177593be31026a87cb537d97efa0833632c6b',
        "Plan creation is a single insert after validation; no existing row is changed and duplicates are left to the table's constraint.",
    ),
    'apps/admin_api/tasks.py::_claim_job::save#1': (
        '1b4a2c8826156b804e17cda7710bdedfbd9a8d852624af9140addf20a1e4b9b0',
        'The import job and its actor are FOR UPDATE under the space lock and must be PENDING before it is failed for lost authority.',
    ),
    'apps/admin_api/tasks.py::_claim_job::save#2': (
        '1b4a2c8826156b804e17cda7710bdedfbd9a8d852624af9140addf20a1e4b9b0',
        'Same locked PENDING job: failed when the module was switched off after upload.',
    ),
    'apps/admin_api/tasks.py::_claim_job::save#3': (
        '1b4a2c8826156b804e17cda7710bdedfbd9a8d852624af9140addf20a1e4b9b0',
        'The PENDING test and the move to RUNNING happen on the locked job, so one worker claims it.',
    ),
    'apps/admin_api/views_categories.py::CategoryListCreateView.create::create#1': (
        'b22e9b9e52a8e4a88ba108412c72371ba39fcad9443ae701716d9b52f55f6b71',
        'DRF create of a category; the unique constraint on the table is what refuses a concurrent duplicate, the gate only hides the space.',
    ),
    'apps/admin_api/views_machine_job_board.py::JobSettingsView.put::save#1': (
        '2118d09a3e48d39c8131d3d908daca1ef13d49d26a34399611e576a5e0b4b441',
        'resolve locks the space through require_module_locked before the policy is loaded, so the first policy row is saved by one request at a time.',
    ),
    'apps/admin_api/views_machine_job_board.py::JobSettingsView.put::save#2': (
        '2118d09a3e48d39c8131d3d908daca1ef13d49d26a34399611e576a5e0b4b441',
        'Same space lock: the changed fields are compared and saved on the policy read under it.',
    ),
    'apps/admin_api/views_machine_type_pricing.py::MachineTypePricingDetailView.put::get_or_create#1': (
        '164b15495395a866e2345224bc028a5a9529f14a7d74f0792883ac4e4bb6bd8d',
        'Space lock then get_or_create on the pricing row FOR UPDATE; the expected_updated_at token is compared on the locked row.',
    ),
    'apps/admin_api/views_machine_types.py::MachineTypeListCreateView.post::save#1': (
        'a515e060d5eafcc6c69dac02e25ff2fb5df94add5d061e4da896345181814a97',
        'require_module_locked holds the space, name and slug are checked under it and uniq_lab_machinetype_slug backs the slug.',
    ),
    'apps/admin_api/views_platform.py::PlatformEmailSettingsSerializer.update::save#1': (
        '63ea4ad85b8fea9ea65116091016b69a73c83686f1d9d970d6467d74ed3fd988',
        'The single settings row is taken FOR UPDATE again and the host-change password rule runs on that copy.',
    ),
    'apps/admin_api/views_platform_payments.py::PlatformStripeConnectSettingsView._save::save#1': (
        '7952b9b707763aad0862f12853aa7f01ef126ca67401d85aac5fbe3e9dd6e529',
        "The Connect settings row FOR UPDATE replaces the serializer's instance before snapshot and save.",
    ),
    'apps/operations/cloud_jobs/journal.py::prepare::bulk_create#1': (
        'b9641c0b4530a52ee94d39844822cf49bf7e78a47bbf4e5d6ec462ce6ef4496e',
        "bulk_create with ignore_conflicts on the unique task key; a second scheduler's insert is dropped and the rows are read back.",
    ),
    'apps/operations/first_seen.py::first_seen::bulk_create#1': (
        '618961712b4178a021f4e1ae479def493f61a59a1becf28fc5c7260e9b05e592',
        'bulk_create with ignore_conflicts on the unique name: the first stamp is never overwritten.',
    ),
    'apps/operations/reminder_services.py::schedule_reminders::update#1': (
        '9a63626d3b0f15c3b6d10378ae403f034ae977c42dc32ed9a0e32ad8e67a7e60',
        'Inside the reminder write boundary; get_or_create on the unique step identity, then an UPDATE filtered on PENDING and a different due time.',
    ),
    'apps/operations/report_delivery_mail.py::give_up::save#1': (
        '414dc7b43d44e280c6ee99f6aaa9a4c440c87962f87365757f895a41874ae235',
        'Space lock then the delivery FOR UPDATE; only a WAITING row is written, from its mail answers when all are in, else as not sent.',
    ),
    'apps/operations/report_export_jobs.py::enqueue::create#1': (
        '1bf51a20682203ab6b71c36bcbd0d5c9ec7c5c3e4ccb2db864860c335fe2c0df',
        'Deployment exports lock the requesting user and space exports lock the space, so the duplicate and queue-of-three checks cannot be passed twice.',
    ),
    'apps/operations/report_export_jobs.py::_run_locked_export::save#1': (
        'f6303a6384e7b6d3579ca1795c33d156664524788b565669415e3fb66cb0f1fa',
        '_claim_export gives one worker the job and the queued row is re-checked FOR UPDATE after the build before it is marked.',
    ),
    'apps/operations/report_schedule_holders.py::take_over::save#1': (
        'c2b78c04cb4dcf91bdd4e033911bb5e1da9ccab626914a835f10de8a3c475ba1',
        'The view locks the schedule FOR UPDATE and reloads it before calling take_over, which writes only the confirmed recipients.',
    ),
    'apps/operations/services_transfers.py::_apply_intra_makerspace_line::create#1': (
        'cde5b69b9a0462cf1db5432098f0804ee97291a4895f7bf951c94ba7af17ccf7',
        "The line's asset or product was selected FOR UPDATE and validated above; this insert records that one move in the same transaction.",
    ),
    'apps/operations/services_transfers.py::_apply_intra_makerspace_line::create#2': (
        'cde5b69b9a0462cf1db5432098f0804ee97291a4895f7bf951c94ba7af17ccf7',
        'Adjustment record of the same locked move, inserted after the box change succeeded.',
    ),
    'apps/operations/stocktake_discipline.py::_advance_schedule::save#1': (
        'aefd232eb24a7529c6306ecfdef30a89064f51cab7742b7b932587c07657944a',
        'Both paths hold the schedule FOR UPDATE; the failed-step path also requires the unchanged due date, so a date advances once.',
    ),
    'apps/operations/views_qr_batch_bulk.py::QrPrintBatchBulkItemsView.post::get_or_create#1': (
        'c3c4480e19b4def8e5ab6e45c1d89b7649fe777a39188eee5544eae7254a7b16',
        'QR and batch modules are locked on the space row and the products FOR UPDATE before get_or_create of the active code.',
    ),
    'apps/operations/views_saved_views.py::views_data::update#1': (
        'cf0c9e79a2f071690906ccb80b0baa1c11570b3bf8446c5fa8a323e6349214a0',
        'Not a database write: replaces owner fields in the serialized list.',
    ),
    'apps/backup/offsite_retention.py::prune_offsite_copies::update#1': (
        '9162b6d6bd3d8030b02b88c4e8e5449878882c5efc88a009ea102e96a80e4e83',
        'Each UPDATE is filtered on the held upload states, so a row already abandoned or pruned is not touched again.',
    ),
    'apps/backup/offsite_reverify.py::reverify_offsite_copies::update#1': (
        '2ed3c5e9387b25a045e24d7782e57aae42dca08787be6ded92900962b827bc11',
        'The UPDATE is restricted to verified or suspect uploads and writes what this read-back just measured.',
    ),
    'apps/backup/recovery.py::set_recovery_principal::save#1': (
        '516bad1dccbcca850dfce9c5d28dae504549abec77288aaaec331caac82a2932',
        'The account row is locked first and must already be a platform superadmin; the quarantine row is locked and checked before the principal is stored, in one transaction.',
    ),
    'apps/backup/services_access.py::_purge_archive::save#1': (
        '4e731903ad6b49f749a8acddc7e13a937820dd98834a4c97745894c44095c0c9',
        'The archive is locked with skip_locked and must still be prunable, so a move that started since the choice is left alone; objects are removed before the row is expired or deleted.',
    ),
    'apps/backup/services_archive_failures.py::_commit_archive_failed::save#1': (
        '6bdeb09031664088fa0fa83f380789db3c51b5b6929b570b3c04756f3f956630',
        'The archive is selected under lock with the expected status and holder, and a published ledger state stops the failure path.',
    ),
    'apps/backup/services_archive_claims.py::_claim_archive::update#1': (
        '79fd336702ec238be88badc3adae020a1195b0f0b8de1b0e87bfc2ddc603c497',
        'One UPDATE filtered on PENDING and no holder claims the build.',
    ),
    'apps/backup/services_archive_claims.py::_claim_promotion::update#1': (
        'ad87eb2f42fd05b528a9913d94114dc3f7d92b11822ffddb4a954f2656227800',
        'One UPDATE filtered on RUNNING and this holder; a build taken over changes nothing.',
    ),
    'apps/backup/services_archives.py::_commit_archive_available::save#1': (
        'c3c75c9cca74d0ec4e58ba18cb9194552fad23399b73682a07b6eaf9b64d0403',
        'The archive is locked with PROMOTING and this holder required, otherwise completion is refused.',
    ),
    'apps/backup/services_runs.py::_schedule_locked::update_or_create#1': (
        '1c74a03de91aff03476140b25cb97b88d4969cc1d9f9083161c41db08604c156',
        'The deployment operation lock is held while the schedule window, the run and the last error are written.',
    ),
    'apps/backup/space_restore_apply.py::_insert::execute#1': (
        '0f3f02a52359886f422a8a565750a3e3857bba48f52e04811c62fea3aadc79b8',
        "Restore runs in the caller's transaction with the space row lock and source gate held; kept tables insert with ON CONFLICT DO NOTHING.",
    ),
    'apps/backup/space_restore_guards.py::PointerDeferral.apply::execute#1': (
        '2cb9c0b00f12b193ba00452bf00cb4348b00acda766d67507caca905e26966d9',
        'Second pass of that same locked restore: sets the pointer columns of rows it has just inserted.',
    ),
    'apps/backup/space_restore_merges.py::drop_selection::update#1': (
        '6b89655c43799deb942814783a171955e9e00aaa3e5c29db1f471a2aea882ed9',
        'Not a database write: resets keys in an in-memory field dictionary.',
    ),
    'apps/backup/space_restore_runner.py::_apply_and_restore_objects::update#1': (
        '80d86eb51eb6e5a4da87c0931f5dd157fa99bfad9158bb23356e90ef4ac67432',
        "Not a database write: update() merges counters into the restore's report dictionary.",
    ),
    'apps/backup/space_restore_services.py::transition::save#1': (
        '32653fb5a9979276096ce972bbe23de50bb095df6084557c60cd98c15c262cc6',
        'Compare-and-set: the operation is selected under lock filtered on the expected stages and returns None if it moved.',
    ),
    'apps/backup/space_restore_skips.py::ArchiveSkips.admit::update#1': (
        'b12a58462b5658235b949a77520a5b3abfde74ad1e1e791844138cd1c3a63757',
        'Not a database write: update() changes the field dictionary of a record before it is restored.',
    ),
    'apps/tenant_migration/external_materialization.py::materialize_external_references::bulk_create#1': (
        'a6864a0d7a44a3f92b7a3b79bd17f25c300543677636d8ee20fca38d87d86630',
        'Materialization holds the import job FOR UPDATE and writes into the brand-new target space; these are full batches of its external references.',
    ),
    'apps/tenant_migration/external_materialization.py::materialize_external_references::bulk_create#2': (
        'a6864a0d7a44a3f92b7a3b79bd17f25c300543677636d8ee20fca38d87d86630',
        'Last partial batch of the same locked import.',
    ),
    'apps/tenant_migration/import_dispatch.py::fail_undispatched_import::update#1': (
        'ce05e71cfedae7a84bc43edccd578a3adc28d5b24de5b4d2e3ecb4c75afbeb08',
        'One UPDATE filtered on MATERIALIZING, this run attempt and no target; a worker that claimed the job leaves nothing to change.',
    ),
    'apps/tenant_migration/import_expiry.py::give_up::save#1': (
        '716d48dba79211e6333e2b540ffa661948477f8641f4c360edbb3b9ec51d0bb2',
        'Both callers pass a job they hold FOR UPDATE; terminal status is preserved and the archive path is taken once from that row.',
    ),
    'apps/tenant_migration/import_faults.py::hold_for_retry::save#1': (
        'c7496c3c772b7fd0a2a22328733b0e957f9c36aa9db9e8e845433f79c4f7f4ff',
        'Called only inside _staging_fence, which confirms this run token still owns the staging lease before the job is marked.',
    ),
    'apps/tenant_migration/import_retry.py::_requeue::update#1': (
        'ad259c2c1b8eccff5aca10089f17a66f95577671d15b52db2e88eac1972dfa99',
        'Under the locked job: only FAILED or COMPLETED may requeue, and its objects are reset in the same transaction.',
    ),
    'apps/tenant_migration/import_retry.py::_requeue::save#1': (
        'ad259c2c1b8eccff5aca10089f17a66f95577671d15b52db2e88eac1972dfa99',
        'The status is read from the job locked by lock_audited_rows before it moves to FINALIZING.',
    ),
    'apps/tenant_migration/missing_pictures.py::empty_uncaptured::update#1': (
        '7161d38d29e42903007a0df2ee0dfd3ab49b4dcf058dcd178cfbea98c2fc4fd9',
        'Runs on a restored database image before the space is used; one UPDATE clears picture keys that are not in the captured ledger.',
    ),
    'apps/tenant_migration/selfhost_move.py::_finish::save#1': (
        '676ae36a4329385be82d60ac48f8b524fb1a6208b6ca19611f0d141fa33b2478',
        'Gate locks, space and move request FOR UPDATE; a move no longer EXPORTING or on another attempt is left alone.',
    ),
    'apps/tenant_migration/tenant_dump_capture.py::_claim_capture::save#1': (
        '9e986b51840bac7542e32e6562ac392da1b6eb16b5d3fd71943920bcc5fade5a',
        'The capture row is locked and must be REQUESTED on the current catalog before it becomes CAPTURING.',
    ),
    'apps/tenant_migration/tenant_dump_capture.py::_complete_capture::save#1': (
        '10a1c237509594f0293c80000513d4e22e426233184061e414a06b43fd21301c',
        'Locked capture that must still be CAPTURING.',
    ),
    'apps/tenant_migration/tenant_dump_derivation.py::_complete_derivation::save#1': (
        '9d479d7f46a66c05f83294486dc1072406fe42bca214604e27bc660e24c51e5f',
        'Locked capture that must still be DERIVING.',
    ),
}

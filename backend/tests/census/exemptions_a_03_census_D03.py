"""D03 per-site review, lane A (apps a-l), decision 827: exact key -> (AST fingerprint, site-specific reason)."""
EXEMPTIONS = {
    'apps/card_designs/designs.py::reset::save#1': (
        '16c6149a034f1e33701033245dab89db710f40b2faaa0b0f47ff6383c3b68f9c',
        '@transaction.atomic; CardDesign fetched select_for_update and delegated to the locked save() with expected_revision'),
    # 1290 sweep: re-pin design revision creation; reviewed guard still holds at apps/card_designs/designs.py:55 (CardDesign row lock)
    'apps/card_designs/designs.py::save::create#1': (
        'b9bd21e2a24cf65a610c53a2e592708ef625ad2a80523d504c8414abdc80d8d9',
        'The atomic save locks the CardDesign and compares expected_revision before incrementing the revision and inserting its history row (apps/card_designs/designs.py:55)'),
    # 1290 sweep: re-pin pending approval withdrawal; reviewed guard still holds at apps/card_designs/designs.py:55 (CardDesign row lock)
    'apps/card_designs/designs.py::save::save#1': (
        'b9bd21e2a24cf65a610c53a2e592708ef625ad2a80523d504c8414abdc80d8d9',
        'The atomic save locks the parent CardDesign and checks the expected revision before withdrawing a pending approval. Submit and decide also take the parent lock (apps/card_designs/designs.py:55)'),
    'apps/card_designs/designs.py::submit::create#1': (
        '7c971243b5a37bb8bc3019c90895e63873abe8936dde1827d79b5ff189b56ce0',
        '@transaction.atomic; CardDesign fetched select_for_update before the pending-approval check and the approval insert'),
    'apps/card_designs/extras.py::write::update_or_create#1': (
        '00fc41a7683b9e03973e62afe1828f124416589a5355890d957558b0c1618be3',
        'CardHolderExtras.update_or_create (Django atomic + select_for_update) writes constants supplied by the holder plus consent timestamp; one row per card, no value derived from a read'),
    'apps/card_designs/font_fetch.py::fetch_family::update#1': (
        '64ac3a4a1b4cea523802c625aab9850705a8e847c6895e65741385aa66389941',
        'per-pk UPDATEs set terminal constants (FAILED/READY with the sha/size of the downloaded bytes); a concurrent fetch of the same catalogue font downloads the same file and writes the same result'),
    'apps/card_designs/font_fetch.py::fetch_family::update#2': (
        '64ac3a4a1b4cea523802c625aab9850705a8e847c6895e65741385aa66389941',
        'per-pk UPDATEs set terminal constants (FAILED/READY with the sha/size of the downloaded bytes); a concurrent fetch of the same catalogue font downloads the same file and writes the same result'),
    'apps/card_designs/font_fetch.py::fetch_family::update#3': (
        '64ac3a4a1b4cea523802c625aab9850705a8e847c6895e65741385aa66389941',
        'per-pk UPDATEs set terminal constants (FAILED/READY with the sha/size of the downloaded bytes); a concurrent fetch of the same catalogue font downloads the same file and writes the same result'),
    'apps/card_designs/history.py::restore::save#1': (
        '38ff2adc5ee24aba3c8582bfa0f70bcf5d0bc5d1a31590f805f1886231d95541',
        'false positive for a write: save() is designs.save, which is @transaction.atomic and fetches the design select_for_update with an expected_revision check'),
    # 1290 sweep: remove terminal save superseded by _finish::update#1; reviewed guard still holds at apps/card_designs/job_runner.py:51 (compare-and-set on job ID, running state and held lease)
    'apps/card_designs/job_runner.py::_finish::update#1': (
        'cf2fa5a913cd1a2817b6c042757db54671f133b8245a06cce5e5a930c1e55c54',
        'compare-and-set on pk, state=RUNNING and lease_until=job.lease_until (apps/card_designs/job_runner.py:51); a superseded worker writes 0 rows and records no audit or schedules part cleanup; race test tests/card_designs/test_job_runner_lease_cas.py::test_reclaimed_lease_rejects_stale_failure'),
    'apps/card_designs/job_runner.py::_process_chunk::update#1': (
        '8d62368ab43d386b21cc4a3c2842d8f605e99cd0e5839a3b42d85f5644b1aafd',
        'compare-and-set on pk, state=RUNNING and lease_until=<claimed lease> (apps/card_designs/job_runner.py:148); a superseded worker writes 0 rows and discards only its new part; race test tests/card_designs/test_job_runner_lease_cas.py::test_reclaimed_lease_rejects_stale_progress_and_discards_its_part'),
    # 1290 sweep: remove progress save superseded by _process_chunk::update#1; reviewed guard still holds at apps/card_designs/job_runner.py:148 (compare-and-set on job ID, running state and claimed lease)
    # 1290 sweep: remove retry save superseded by run_chunk::update#1; reviewed guard still holds at apps/card_designs/job_runner.py:139 (compare-and-set on job ID, running state and claimed lease)
    'apps/card_designs/job_runner.py::run_chunk::update#1': (
        '9bc799b25a8a8c25b11d685c4a967a8d80a8e85f5cbaab84900571f2197655d6',
        'compare-and-set on pk, state=RUNNING and lease_until=claimed_lease (apps/card_designs/job_runner.py:139); a superseded worker leaves attempts and the new lease intact and records no audit; race test tests/card_designs/test_job_runner_lease_cas.py::test_reclaimed_lease_rejects_stale_failure'),
    # 1290 sweep: re-pin card job enqueue; reviewed guard still holds at apps/card_designs/models_jobs.py:65 (makerspace, kind and idempotency key uniqueness)
    'apps/card_designs/jobs.py::enqueue::create#1': (
        'b74dc367929c40fc8b8750696e435bd34af5a1ff419175ba3b8c907312f0f2fc',
        'The job insert runs in a savepoint and maps IntegrityError to a refusal. The bulk-job constraint covers queued and running jobs at apps/card_designs/models_jobs.py:66, and uniq_card_job_idempotency rejects duplicate makerspace, kind and key tuples (apps/card_designs/models_jobs.py:65)'),
    'apps/card_designs/org_default.py::create::get_or_create#1': (
        '16534a80e5382d11175f7a46ed6bc7c64756fe6cc1b23532ae67fd96a3bab9ea',
        'get_or_create delegates to resolution.get_or_create; the design insert is guarded by uniq_card_design_org_default with an IntegrityError re-read'),
    # 1290 sweep: re-pin photo batch creation; reviewed guard still holds at apps/card_designs/photo_batch.py:60 (Makerspace row lock)
    'apps/card_designs/photo_batch.py::create::create#1': (
        '0b47745155d0a32280d323ead446b63539da000911558a5244905a93533d5587',
        'The atomic creator locks the Makerspace before counting draft batches and inserting a new one, serializing the open-batch cap per space (apps/card_designs/photo_batch.py:60)'),
    'apps/card_designs/photo_cleanup.py::accept::update#1': (
        '876043075e44c112f09a62a3d4ea5c08c24d814ec5baa7f319d0d8913db724fe',
        '@transaction.atomic; the CardJob update sets constants (result_key empty, size 0) and is idempotent'),
    'apps/card_designs/photo_cleanup.py::discard::update#1': (
        '07a3568c7708c60fb3c2b2715959670ac77e4221b17d7c68321b0ad2491edfbb',
        'sets the constants result_key="" and result_size=0 by pk; idempotent and no value derived from a read'),
    'apps/data_export/restore_hooks.py::invalidate_download_tokens_after_restore::update#1': (
        '4e9e95d75df84d5ffdea2d0f8913cabf364c2a67e6aa63a4d73079ccb75b3743',
        'restore hook that blanks the bearer digest/expiry columns to constants (CLEARED_DOWNLOAD_BEARER) on rows that still hold one; idempotent and no value is derived from a read'),
    'apps/data_export/services.py::consume_download_token::update#1': (
        'c4cdd38283511650ac33008758642ac9910ee5ddb5c01741d82ddeca28e9ec64',
        'DataExportJob fetched select_for_update inside transaction.atomic; the single-use consumed_at stamp is checked and written under that row lock'),
    'apps/data_export/services.py::create_export_job::create#1': (
        'ff5d5e3fb89acee5a04dfb34a86563bc1bf5d77b844c33b128ead84e6e0434cc',
        'Makerspace row select_for_update inside transaction.atomic serialises the quota check and the new DataExportJob insert (docstring states this)'),
    'apps/data_export/services.py::issue_download_token::update#1': (
        '830091d3ada73ca5fe4d31daa9a195873658921bcb8af39e9d6b3b95b6681cbb',
        'DataExportJob fetched select_for_update inside transaction.atomic; availability and expiry are checked on the locked row before the digest is replaced'),
    'apps/data_export/subject_services.py::create_subject_export::create#1': (
        'c726ab6960346b9769159e326df22371191d1963df9b67b6a47ceca71c3ab413',
        'subject_write gate plus require_feature_locked (locks the makerspace row); the once-per-day throttle check, quota check and job insert run under that lock'),
    'apps/devices/services_adapter_commands.py::enqueue::create#1': (
        'f312f9b3675ac39805b557ed9ce614a39737ea5f44d50a6444bf04872ba136b6',
        'the function takes select_for_update (device = Device.objects.select_for_update().get(pk=binding.device_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/devices/services_adapter_pin.py::_check_pin::save#1': (
        'f23bced4f4a205968db525d209aae85b88c4dad17489967e7d78dccd9a25566c',
        'the function takes select_for_update (row = AdapterCredential.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/devices/services_adapter_pin.py::_check_pin::save#2': (
        'f23bced4f4a205968db525d209aae85b88c4dad17489967e7d78dccd9a25566c',
        'the function takes select_for_update (row = AdapterCredential.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/devices/services_adapter_pin.py::_nfc::save#1': (
        '5f38cd991f28b160200b514bc5e2265e4c2e675dccff7dc28e9f8a0537d05da9',
        'the function takes select_for_update (row = AdapterCredential.objects.select_for_update().filter(makerspace=makerspace, kind="nf) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/devices/services_adapter_webhook.py::_record::update#1': (
        'e63513b102aa55713db74d3001385d0b122ab727d00f5f487db210eab4b7ed97',
        'the function takes select_for_update (row = AdapterWebhookDelivery.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/devices/services_commands.py::lease_command::save#1': (
        '3be5ba06d53b88bf362ddd8ee813ae1eccfad1b43735003ed279ce24461e3aee',
        'the function takes select_for_update (candidates = DeviceCommand.objects.select_for_update(skip_locked=True).filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/devices/services_commands.py::lease_command::save#2': (
        '3be5ba06d53b88bf362ddd8ee813ae1eccfad1b43735003ed279ce24461e3aee',
        'the function takes select_for_update (candidates = DeviceCommand.objects.select_for_update(skip_locked=True).filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/devices/services_commands.py::lease_command::save#3': (
        '3be5ba06d53b88bf362ddd8ee813ae1eccfad1b43735003ed279ce24461e3aee',
        'the function takes select_for_update (candidates = DeviceCommand.objects.select_for_update(skip_locked=True).filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/devices/services_integration_reports.py::_attach::create#1': (
        '18ff93174632e922a8e948fb021e45938aad14a9e0fd8d78a9d4a4180ad1d4d0',
        'the function takes select_for_update (request = MachineServiceRequest.objects.select_for_update(no_key=True).filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/devices/services_integration_reports.py::_attach::create#2': (
        '18ff93174632e922a8e948fb021e45938aad14a9e0fd8d78a9d4a4180ad1d4d0',
        'the function takes select_for_update (request = MachineServiceRequest.objects.select_for_update(no_key=True).filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/devices/services_label_commands.py::create_label_command::create#1': (
        'cf44c555bbb5591447d57653323adf7a2343e5ea6778e55c8774628e00e596a8',
        'the function takes select_for_update (device = get_object_or_404(devices.select_for_update(), pk=device_id, makerspace=makerspac) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/devices/services_label_commands.py::create_label_command::create#2': (
        'cf44c555bbb5591447d57653323adf7a2343e5ea6778e55c8774628e00e596a8',
        'the function takes select_for_update (device = get_object_or_404(devices.select_for_update(), pk=device_id, makerspace=makerspac) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/devices/services_label_delivery.py::fail_label::save#1': (
        '52a1e8bad82c55590bfafa744dff3529769f915b5c8460f99b4e1465eeb800e7',
        'the function takes select_for_update (label = label or LabelPrintCommand.objects.select_for_update().filter(command=command).fir) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/devices/services_printer_bindings.py::create_binding::create#1': (
        'e65c4d12557e9c147c2bbeecb7517ee7fdc104c88de59134d4493fced8438dab',
        'the function takes select_for_update (device = Device.objects.select_for_update().filter(pk=device_id, makerspace=makerspace).fi) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/devices/services_printer_jobs.py::create_job::create#1': (
        'cf547f76b0391c7440070213c3c2ae7eec5fd1804f51de6f726cd177cdbc34f0',
        'the function takes select_for_update (device = Device.objects.select_for_update().filter(pk=identity["device_id"], makerspace=ma) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/devices/services_printer_jobs.py::create_job::create#2': (
        'cf547f76b0391c7440070213c3c2ae7eec5fd1804f51de6f726cd177cdbc34f0',
        'the function takes select_for_update (device = Device.objects.select_for_update().filter(pk=identity["device_id"], makerspace=ma) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/encryption/account_services.py::prepare_account_key::create#1': (
        '4988550b8fcee6cf82bb3a295a4420293128769ca2bc7363e7dec18abcf8a6ef',
        'the function takes select_for_update (fence, _ = PiiAccountWriteFence.objects.select_for_update().get_or_create(user_id=user_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/encryption/account_services.py::prepare_account_key::get_or_create#1': (
        '4988550b8fcee6cf82bb3a295a4420293128769ca2bc7363e7dec18abcf8a6ef',
        'the function takes select_for_update (fence, _ = PiiAccountWriteFence.objects.select_for_update().get_or_create(user_id=user_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/encryption/account_services.py::revoke_account_keys::update#1': (
        'fe044f4b3e0796c55af6ae0f7f1da06e93eaaf32c7d06bdfb7e970ccade90f2f',
        'the function takes select_for_update (user = User.objects.select_for_update().get(pk=user_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/encryption/account_services.py::rotate_account_key::create#1': (
        '133468102727efa216abfdb5e0a2cf85040fda9dd3ebfa897291dd40ae141dd1',
        'the function takes select_for_update (fence = PiiAccountWriteFence.objects.select_for_update().get(user_id=user_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/encryption/account_services.py::rotate_account_key::save#1': (
        '133468102727efa216abfdb5e0a2cf85040fda9dd3ebfa897291dd40ae141dd1',
        'the function takes select_for_update (fence = PiiAccountWriteFence.objects.select_for_update().get(user_id=user_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/encryption/account_services.py::rotate_account_key::save#2': (
        '133468102727efa216abfdb5e0a2cf85040fda9dd3ebfa897291dd40ae141dd1',
        'the function takes select_for_update (fence = PiiAccountWriteFence.objects.select_for_update().get(user_id=user_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/encryption/management/commands/backfill_scoped_pii.py::Command.handle::save#1': (
        '0e282dd7f788835f0ea4a66a70de26fcd0044bdb8830b37c118283a046598ca0',
        'the function takes select_for_update (rows = list(model.objects.select_for_update().filter(pk__in=ids).order_by("pk"))) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/encryption/management/commands/bind_pii_search_key.py::Command.handle::create#1': (
        '7a0b7db0b981759fe723eb6bc0d42670bd92e8acfb3db7146a97e58cf4191f99',
        'the function takes select_for_update (list(SearchKeyGeneration.objects.select_for_update().all())) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/encryption/rekey_rows.py::reencrypt_rows::execute#1': (
        '6e5b0be978786ab0899ba17d658ce4b11b588d5a9f6a44928163eab9d3738fe1',
        'the function takes select_for_update (for row in model._base_manager.select_for_update().filter(pk__in=ids).order_by("pk"):) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/encryption/services.py::get_or_create_active_dek::create#1': (
        'bf3f16327fc2a61854e2b1a83a51e9fd14caeac271d8ddc417e0e8e1adba9277',
        'the function takes select_for_update (makerspace = Makerspace.objects.select_for_update().get(pk=makerspace_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/encryption/services.py::rotate_dek::create#1': (
        '9f26419775ffdc857ee797191eda48f92a2358cf09e979f047f3be6ac927abd3',
        'the function takes select_for_update (makerspace = Makerspace.objects.select_for_update().get(pk=makerspace_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/encryption/tenant_preparation.py::deferred_tenant_key.publish::save#1': (
        'c5a21d51e3963d7b65daaa8b6351132318c2b93cb8844cc9f50f0e2ff03265d3',
        'the function takes select_for_update (space = Makerspace.objects.select_for_update(no_key=True).get(pk=makerspace_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/encryption/tenant_preparation.py::prepare_tenant_key::create#1': (
        '9243ab145396024e7da59d43e90b38990e6f6f3a0ded52ea00786f4a2ed84d46',
        'the function takes select_for_update (space = Makerspace.objects.select_for_update().get(pk=makerspace_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/encryption/write_fence.py::reopen::save#1': (
        '299c416ac8f8f51e46ae0cbe7881ded2a370af7164e984fd54a8cf34076ecadc',
        'the function takes select_for_update (global_fence = PiiGlobalWriteFence.objects.select_for_update().get(pk=1)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/event_reimbursements/award_workflow.py::decide::create#1': (
        '4af1cfd29f7efd7b01b67d1ab8f2fa8b2f67875af99b1b390b395d8dfd06d36e',
        'the function takes select_for_update (programme = ReimbursementProgramme.objects.select_for_update().get(event=ctx.event)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/event_reimbursements/award_workflow.py::decide::create#2': (
        '4af1cfd29f7efd7b01b67d1ab8f2fa8b2f67875af99b1b390b395d8dfd06d36e',
        'the function takes select_for_update (programme = ReimbursementProgramme.objects.select_for_update().get(event=ctx.event)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/event_reimbursements/claim_commands.py::receipt_override::create#1': (
        'd9264d570f5defc248becba540088cd92b3fbd5342f536636f3f146e8dfdd922',
        'the function takes select_for_update (list(ReimbursementProgramme.objects.select_for_update().filter(event_id__in=event_ids).ord) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/event_reimbursements/claim_commands.py::receipt_override::create#2': (
        'd9264d570f5defc248becba540088cd92b3fbd5342f536636f3f146e8dfdd922',
        'the function takes select_for_update (list(ReimbursementProgramme.objects.select_for_update().filter(event_id__in=event_ids).ord) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/event_reimbursements/claim_decisions.py::decide::create#1': (
        'fa9061fa9f87c6edc42367059659bf2899b6be3cb0c5a2e7a66c43d70e7905a5',
        'the function takes select_for_update (reservation = BudgetReservation.objects.select_for_update().get(award=award, pool=pool)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/event_reimbursements/claim_decisions.py::decide::create#2': (
        'fa9061fa9f87c6edc42367059659bf2899b6be3cb0c5a2e7a66c43d70e7905a5',
        'the function takes select_for_update (reservation = BudgetReservation.objects.select_for_update().get(award=award, pool=pool)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/event_reimbursements/claim_workflow.py::appeal::create#1': (
        '931f375c2dfce64fcb0903a7cb76afa30dca9cb98769f47e4d3fb4b6d3aaa2e4',
        'the function takes select_for_update (reservation = BudgetReservation.objects.select_for_update().get(pool=pool, award=award)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/event_reimbursements/claim_workflow.py::close_by_cancellation_locked::save#2': (
        'c940a06505625fd93aa24e56af1830139684b7e299c2b078eea4d37d7f7e0a22',
        'the function takes select_for_update (appeal = ClaimAppeal.objects.select_for_update().filter(claim=claim, resolution_at__isnull) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/event_reimbursements/claim_workflow.py::submit::create#1': (
        '050f5ff58b0373a07cc532b9667b0b4430f6ce978487050c9b988a8972ca3c66',
        'the function takes select_for_update (EventPayoutObligation.objects.select_for_update().filter(source_kind="event_reimbursement") before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/event_reimbursements/claim_workflow.py::submit::create#2': (
        '050f5ff58b0373a07cc532b9667b0b4430f6ce978487050c9b988a8972ca3c66',
        'the function takes select_for_update (EventPayoutObligation.objects.select_for_update().filter(source_kind="event_reimbursement") before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/event_reimbursements/pools.py::create_crew_pool::create#1': (
        '2015da82548716c38bdd265e8b4217a78490434644b2ff935aa1c2c1aefa0c2e',
        'the function takes select_for_update (programme = ReimbursementProgramme.objects.select_for_update().filter(event=ctx.event).fir) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/event_reimbursements/pools.py::create_crew_pool::save#1': (
        '2015da82548716c38bdd265e8b4217a78490434644b2ff935aa1c2c1aefa0c2e',
        'the function takes select_for_update (programme = ReimbursementProgramme.objects.select_for_update().filter(event=ctx.event).fir) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/event_reimbursements/request_workflow.py::create_draft::create#1': (
        '5d488413b38d825758479340bb36cd51994bd48c4d8b20cc4b0ca59cce812b56',
        'the function takes select_for_update (programme = ReimbursementProgramme.objects.select_for_update().get(event=ctx.event, enable) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/event_reimbursements/staff_claims.py::file_claim::create#1': (
        '0588e222eecd3342953f3c466d7cf474f58e9564dedfa69d4b152da84f6d7cdf',
        'the function takes select_for_update (programme = ReimbursementProgramme.objects.select_for_update().filter(event=ctx.event).fir) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/event_reimbursements/tasks.py::sweep_admitted::save#1': (
        'd7b5f62cd48b2c3b7c5a654b702be60b8f9090600b8eb69c740b6373435fd577',
        'the function takes select_for_update (EventSeries.objects.select_for_update().get(pk=seed.series_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/answer_derivations/lifecycle.py::date_changed_locked::save#1': (
        '864a7b98d05157d01928f24bf0c5718aa1ede13fefb23d1702cb410181384ee8',
        'the function takes select_for_update (rows = subject_model(kind).objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/answer_derivations/lifecycle.py::lock_subject_locked::save#1': (
        'fb5cfa4910dd865e42a20bb3ba3830012248e2e1b5f3f2cbf89fcc9b1ba4d828',
        'the function takes select_for_update (rows = list(EventAnswerDerivation.objects.select_for_update().filter(**subject_filter(subj) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/answer_derivations/lifecycle.py::reopen_subject_locked::save#1': (
        '56396df57fb4cfe3a74f5c78a014d83809010009aa647d358bfcfb537b6b539e',
        'source is resolve_subject(subject, lock=True) (lifecycle.py:145), which row-locks the subject before the derivation rows at line 146'),
    'apps/events/answer_derivations/lifecycle.py::review_date_locked::save#1': (
        '2883ae0e657e209d3eeb40c83455b79b21e1e16f23da602eaadeecdb6719e960',
        'source is resolve_subject(subject, lock=True) (lifecycle.py:27), which row-locks the subject before the derivation rows at line 28'),
    'apps/events/answer_derivations/workflow.py::insert_prepared_locked::save#1': (
        '0156e5a0a4223ad2766b1e95cbf62fbc18598c4f315acadae8b4de29fb58db9f',
        'subject_row is locked by the aggregate caller under account fences plus event locks (require_locks/require_owner_fence at lines 78-80); the quoted derivation rows are children'),
    'apps/events/attendance_confirmation.py::reply::save#1': (
        'b2a6b47014ab31a2d0f3bd6c5ddb8abea232a64a242073abb58a13931f36c30f',
        'the function takes select_for_update (row = EventAttendanceReply.objects.select_for_update().filter(registration=registration).f) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/booking_decision_service.py::_create_once::create#1': (
        'd17f28e8c7496dbfcd42eb65d187afb107ab878cfa8605eeef8c7da5682823e2',
        'the function takes select_for_update (spaces = {row.pk: row for row in BookableSpace.objects.select_for_update(nowait=True, of=() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/calendar_feed_tokens.py::issue_or_rotate::create#1': (
        '06044aa4e0dc1f7860fcd26e2ae4ef20bea443c28af87f4e3d776062dcc890a2',
        'the function takes select_for_update (User.objects.select_for_update().get(pk=user.pk)  # serialize issue and rotation per perso) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/cancellation_policy.py::set_override::get_or_create#1': (
        '625a1ac3c7371818df3439781b678e0eb580b0014934cbb0ca0c6417fc80728c',
        'the function takes select_for_update (row, _ = EventSalesSettings.objects.select_for_update().get_or_create() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/certificates/batches.py::run_chunk::save#1': (
        '6d6e7b4c0134055d13e01aee1520bd033a22589b2b63c84506966927646cbed1',
        'the function takes select_for_update (batch = CertificateIssueBatch.objects.select_for_update().get(pk=batch_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/certificates/batches.py::run_chunk::save#2': (
        '6d6e7b4c0134055d13e01aee1520bd033a22589b2b63c84506966927646cbed1',
        'the function takes select_for_update (batch = CertificateIssueBatch.objects.select_for_update().get(pk=batch_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/certificates/batches.py::run_chunk::save#3': (
        '6d6e7b4c0134055d13e01aee1520bd033a22589b2b63c84506966927646cbed1',
        'the function takes select_for_update (batch = CertificateIssueBatch.objects.select_for_update().get(pk=batch_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/certificates/clone_designs.py::copy_designs_locked::create#1': (
        '4cf1073e841469ee0506cc52401a6477d6d7fee2758b9bd60faf4be1dbcb6730',
        'call-chain proof: every caller path ends inside a lock-taking context (_duplicate_fenced <- events/services_clone.py:_duplicate_event [with fences]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/certificates/clone_designs.py::copy_designs_locked::create#2': (
        '4cf1073e841469ee0506cc52401a6477d6d7fee2758b9bd60faf4be1dbcb6730',
        'call-chain proof: every caller path ends inside a lock-taking context (_duplicate_fenced <- events/services_clone.py:_duplicate_event [with fences]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/certificates/commands.py::change_certificate::create#1': (
        '1e048b1e9293acb7111bdfb6c0fb0c2a61e5fbae6095aba266fbba147d020c9c',
        'the function takes select_for_update (row = get_object_or_404(EventAttendanceCertificate.objects.select_for_update(), pk=certifi) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/certificates/holder.py::set_holder_name::update#1': (
        '2d86a525a980adf787a6a6a6cd9ea7f6291a8b21efa09dbc5273f2107eecf478',
        'the function takes select_for_update (locked = EventAttendanceCertificate.objects.select_for_update().get(pk=row.pk, recipient_m) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/certificates/library.py::save::create#1': (
        'b17cc51baaeabe30f3820e9eb61c18c6fc4dab2821b28191e9f688837593dbe6',
        'tenant_command(makerspace_id, actor) wraps the body (library.py:65) so the tenant is locked before the insert; a new Template row is not visible to any other writer until commit'),
    'apps/events/certificates/library.py::save::create#2': (
        'b17cc51baaeabe30f3820e9eb61c18c6fc4dab2821b28191e9f688837593dbe6',
        'revision child of the Template locked select_for_update at library.py:72 or created in this transaction at line 82, all inside tenant_command'),
    'apps/events/certificates/library.py::save::create#3': (
        'b17cc51baaeabe30f3820e9eb61c18c6fc4dab2821b28191e9f688837593dbe6',
        'command receipt written inside tenant_command after the operation_id replay check at lines 66-70; the Template is locked at line 72 or created at line 82'),
    'apps/events/certificates/library_capture.py::capture::create#1': (
        '4122d2b43799fc37a6c7d8aebf0b278ce6f96f4bca0eefb89ca3624c29e333b6',
        'the function takes select_for_update (receipt = Command.objects.select_for_update().filter(makerspace=space, operation_id=operat) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/certificates/library_capture.py::capture::create#2': (
        '4122d2b43799fc37a6c7d8aebf0b278ce6f96f4bca0eefb89ca3624c29e333b6',
        'the function takes select_for_update (receipt = Command.objects.select_for_update().filter(makerspace=space, operation_id=operat) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
}

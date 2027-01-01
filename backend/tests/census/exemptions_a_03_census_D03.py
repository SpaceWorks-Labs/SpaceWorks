"""D03 per-site review, lane A (apps a-l), decision 827: exact key -> (AST fingerprint, site-specific reason)."""
EXEMPTIONS = {
    'apps/card_designs/designs.py::reset::save#1': (
        'c4e4f5b24877c183ec1518406b0cbf3ac4536ae9fded160fa275de2aaac52324',
        '@transaction.atomic; CardDesign fetched select_for_update and delegated to the locked save() with expected_revision'),
    # 1290 sweep: re-pin design revision creation; reviewed guard still holds at apps/card_designs/designs.py:55 (CardDesign row lock)
    'apps/card_designs/designs.py::save::create#1': (
        '11503e5fbb6329d9becc84526b0e86da4ac8f52f063baa8e607c918881a5e273',
        'The atomic save locks the CardDesign and compares expected_revision before incrementing the revision and inserting its history row (apps/card_designs/designs.py:55)'),
    # 1290 sweep: re-pin pending approval withdrawal; reviewed guard still holds at apps/card_designs/designs.py:55 (CardDesign row lock)
    'apps/card_designs/designs.py::save::save#1': (
        '11503e5fbb6329d9becc84526b0e86da4ac8f52f063baa8e607c918881a5e273',
        'The atomic save locks the parent CardDesign and checks the expected revision before withdrawing a pending approval. Submit and decide also take the parent lock (apps/card_designs/designs.py:55)'),
    'apps/card_designs/designs.py::submit::create#1': (
        'b1cf6c651c1c75d95c6d6cb3623e784a88c38669ecede9baf3ab1e0ba0e49ee8',
        '@transaction.atomic; CardDesign fetched select_for_update before the pending-approval check and the approval insert'),
    'apps/card_designs/extras.py::write::update_or_create#1': (
        '67230d561ca34cd922dcd578fce86dbb96bb224963748f023004d47873d55919',
        'CardHolderExtras.update_or_create (Django atomic + select_for_update) writes constants supplied by the holder plus consent timestamp; one row per card, no value derived from a read'),
    'apps/card_designs/font_fetch.py::fetch_family::update#1': (
        '03e8096529602281a9cefa67dab959efce7026520b94034a3107b873d0d831a8',
        'per-pk UPDATEs set terminal constants (FAILED/READY with the sha/size of the downloaded bytes); a concurrent fetch of the same catalogue font downloads the same file and writes the same result'),
    'apps/card_designs/font_fetch.py::fetch_family::update#2': (
        '03e8096529602281a9cefa67dab959efce7026520b94034a3107b873d0d831a8',
        'per-pk UPDATEs set terminal constants (FAILED/READY with the sha/size of the downloaded bytes); a concurrent fetch of the same catalogue font downloads the same file and writes the same result'),
    'apps/card_designs/font_fetch.py::fetch_family::update#3': (
        '03e8096529602281a9cefa67dab959efce7026520b94034a3107b873d0d831a8',
        'per-pk UPDATEs set terminal constants (FAILED/READY with the sha/size of the downloaded bytes); a concurrent fetch of the same catalogue font downloads the same file and writes the same result'),
    'apps/card_designs/history.py::restore::save#1': (
        '778633f70559dc732e505775cf5a341eb809cb73ddbde59932bdda2d8fe185f6',
        'false positive for a write: save() is designs.save, which is @transaction.atomic and fetches the design select_for_update with an expected_revision check'),
    # 1290 sweep: remove terminal save superseded by _finish::update#1; reviewed guard still holds at apps/card_designs/job_runner.py:51 (compare-and-set on job ID, running state and held lease)
    'apps/card_designs/job_runner.py::_finish::update#1': (
        'd4082d7237f3b420032df3f87f77f5bed92eb5b2bb869ba877f66ddfea9c3dda',
        'compare-and-set on pk, state=RUNNING and lease_until=job.lease_until (apps/card_designs/job_runner.py:51); a superseded worker writes 0 rows and records no audit or schedules part cleanup; race test tests/card_designs/test_job_runner_lease_cas.py::test_reclaimed_lease_rejects_stale_failure'),
    'apps/card_designs/job_runner.py::_update_owned::update#1': ('0cc171ce9b33bee0f627792254c072892f2e6223feca634c4977407997c62eb6', "Admits the job's tenant and updates only the running row whose lease still matches. A superseded worker leaves the current claim alone and discards only its new part."),
    'apps/card_designs/job_runner.py::_claim::save#1': ('7707d251e76525e0a6259503f7301792b6548d15e83b7761be507e501479f49a', 'Locks the tenant and takes a skip-locked row lock before judging job state and lease expiry. The writer sets the lease only while holding that exact row lock.'),
    # 1290 sweep: re-pin card job enqueue; reviewed guard still holds at apps/card_designs/models_jobs.py:65 (makerspace, kind and idempotency key uniqueness)
    'apps/card_designs/jobs.py::enqueue::create#1': (
        'cfabe8d98e5096d72146f8f7b5e326eb88a1b810e756f0866cfda59cf7ae0bf0',
        'The job insert runs in a savepoint and maps IntegrityError to a refusal. The bulk-job constraint covers queued and running jobs at apps/card_designs/models_jobs.py:66, and uniq_card_job_idempotency rejects duplicate makerspace, kind and key tuples (apps/card_designs/models_jobs.py:65)'),
    'apps/card_designs/org_default.py::create::get_or_create#1': (
        'ca48eaaa4240032ebabca85ce44fcb24f7bc788688121cf5fc63ef00d0111bfe',
        'get_or_create delegates to resolution.get_or_create; the design insert is guarded by uniq_card_design_org_default with an IntegrityError re-read'),
    # 1290 sweep: re-pin photo batch creation; reviewed guard still holds at apps/card_designs/photo_batch.py:60 (Makerspace row lock)
    'apps/card_designs/photo_batch.py::create::create#1': (
        'd182d6eef77dec6484a8b8a5d3efd07d1e0fc29497b8910bcc8f3f4e20d67905',
        'The atomic creator locks the Makerspace before counting draft batches and inserting a new one, serializing the open-batch cap per space (apps/card_designs/photo_batch.py:60)'),
    'apps/card_designs/photo_cleanup.py::_delete_consumed_candidate::save#1': (
        'bfabfa772eb10b5cd675216a9b08ca685e06b58557fcfc40aaa920847b5499e3',
        'The post-commit cleanup admits the tenant, locks the still-consumed job with the matching result key, and holds the lock through deletion and the column-limited save.'),
    'apps/data_export/restore_hooks.py::invalidate_download_tokens_after_restore::update#1': (
        '4e9e95d75df84d5ffdea2d0f8913cabf364c2a67e6aa63a4d73079ccb75b3743',
        'restore hook that blanks the bearer digest/expiry columns to constants (CLEARED_DOWNLOAD_BEARER) on rows that still hold one; idempotent and no value is derived from a read'),
    'apps/data_export/services.py::create_export_job::create#1': (
        'c67a7bd8cb37b9d8b8a1be683f75962b8695871824eb29e1f52c0965f23f0bb8',
        'Makerspace row select_for_update inside transaction.atomic serialises the quota check and the new DataExportJob insert (docstring states this)'),
    'apps/data_export/subject_services.py::create_subject_export::create#1': (
        '854e1b5209a49d2f21a35ae9eddba18763964d4071b82d2a1634dba0dbe6a934',
        'subject_write gate plus require_feature_locked (locks the makerspace row); the once-per-day throttle check, quota check and job insert run under that lock'),
    'apps/devices/services_adapter_commands.py::enqueue::create#1': (
        '2db1281d7e7ddbc7cb520197e2a2793e73eeaff5d4f7de90a83594c0fd58e11e',
        'the function takes select_for_update (device = Device.objects.select_for_update().get(pk=binding.device_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/devices/services_adapter_pin.py::_check_pin::save#1': (
        'f23bced4f4a205968db525d209aae85b88c4dad17489967e7d78dccd9a25566c',
        'the function takes select_for_update (row = AdapterCredential.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/devices/services_adapter_pin.py::_check_pin::save#2': (
        'f23bced4f4a205968db525d209aae85b88c4dad17489967e7d78dccd9a25566c',
        'the function takes select_for_update (row = AdapterCredential.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/devices/services_adapter_pin.py::_nfc::save#1': (
        '9d44a6a218f3b0a9781a462cd1eb7321d7769e5461f975ccf074a2f72e5db293',
        'the function takes select_for_update (row = AdapterCredential.objects.select_for_update().filter(makerspace=makerspace, kind="nf) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/devices/services_adapter_webhook.py::_record::update#1': (
        'ed4e13a3dab1ec351f17a9f768d8c6fe3e1de6e2afcda5e2645f9c2ff65cb27c',
        'the function takes select_for_update (row = AdapterWebhookDelivery.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/devices/services_commands.py::lease_command::save#1': (
        '6dae43662589242ce3bbd6e8173675c5f0a1c6c998eaa8f069766f06e3022891',
        'the function takes select_for_update (candidates = DeviceCommand.objects.select_for_update(skip_locked=True).filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/devices/services_commands.py::lease_command::save#2': (
        '6dae43662589242ce3bbd6e8173675c5f0a1c6c998eaa8f069766f06e3022891',
        'the function takes select_for_update (candidates = DeviceCommand.objects.select_for_update(skip_locked=True).filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/devices/services_commands.py::lease_command::save#3': (
        '6dae43662589242ce3bbd6e8173675c5f0a1c6c998eaa8f069766f06e3022891',
        'the function takes select_for_update (candidates = DeviceCommand.objects.select_for_update(skip_locked=True).filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/devices/services_label_commands.py::create_label_command::create#1': (
        '0c4b2d7b81b4d79878507270dc46f1f2586e82db5ce6de022aea072746037a85',
        'the function takes select_for_update (device = get_object_or_404(devices.select_for_update(), pk=device_id, makerspace=makerspac) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/devices/services_label_commands.py::create_label_command::create#2': (
        '0c4b2d7b81b4d79878507270dc46f1f2586e82db5ce6de022aea072746037a85',
        'the function takes select_for_update (device = get_object_or_404(devices.select_for_update(), pk=device_id, makerspace=makerspac) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/devices/services_label_delivery.py::fail_label::save#1': (
        '52a1e8bad82c55590bfafa744dff3529769f915b5c8460f99b4e1465eeb800e7',
        'the function takes select_for_update (label = label or LabelPrintCommand.objects.select_for_update().filter(command=command).fir) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/devices/services_printer_bindings.py::create_binding::create#1': (
        '389d30209fe890accf8e54ec9545106e80ddcce7f8949de9a24c0af6f5e87773',
        'the function takes select_for_update (device = Device.objects.select_for_update().filter(pk=device_id, makerspace=makerspace).fi) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/devices/services_printer_jobs.py::create_job::create#1': (
        '29b9be08978a815a5143fca5eb857589fdc2fc9d6a1a8583cc8be38440f63975',
        'the function takes select_for_update (device = Device.objects.select_for_update().filter(pk=identity["device_id"], makerspace=ma) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/devices/services_printer_jobs.py::create_job::create#2': (
        '29b9be08978a815a5143fca5eb857589fdc2fc9d6a1a8583cc8be38440f63975',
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
        '8fbccbe01b791a8bac550d4c160248805135a05f680dd59426691f15a1f928fe',
        'the function takes select_for_update (fence = PiiAccountWriteFence.objects.select_for_update().get(user_id=user_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/encryption/account_services.py::rotate_account_key::save#1': (
        '8fbccbe01b791a8bac550d4c160248805135a05f680dd59426691f15a1f928fe',
        'the function takes select_for_update (fence = PiiAccountWriteFence.objects.select_for_update().get(user_id=user_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/encryption/account_services.py::rotate_account_key::save#2': (
        '8fbccbe01b791a8bac550d4c160248805135a05f680dd59426691f15a1f928fe',
        'the function takes select_for_update (fence = PiiAccountWriteFence.objects.select_for_update().get(user_id=user_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/encryption/management/commands/backfill_scoped_pii.py::Command.handle::save#1': (
        'd99ea879df3db705411fe375f04aef56427d2a90ceb366f8cbb1ff25748266c2',
        'the function takes select_for_update (rows = list(model.objects.select_for_update().filter(pk__in=ids).order_by("pk"))) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/encryption/management/commands/bind_pii_search_key.py::Command.handle::create#1': (
        'fd5af8cb8fc80a0f732d3cb43da1a3d0b0d3b785502b16fdea81d23d6305b9c8',
        'the function takes select_for_update (list(SearchKeyGeneration.objects.select_for_update().all())) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/encryption/rekey_rows.py::reencrypt_rows::execute#1': (
        '2af22de6390108fc08071da1d67fa24ab0ffce182fd7eede18c972847af225f1',
        'the function takes select_for_update (for row in model._base_manager.select_for_update().filter(pk__in=ids).order_by("pk"):) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/encryption/tenant_preparation.py::deferred_tenant_key.publish::save#1': (
        '21486382573216df7b2a35b1e25888add7b70b7f4d840242a691d597e21aad62',
        'the function takes select_for_update (space = Makerspace.objects.select_for_update(no_key=True).get(pk=makerspace_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/encryption/tenant_preparation.py::prepare_tenant_key::create#1': (
        'df90685d39d0929b5bfd6004b3eb562a886bf408f7fba6eb4acab66ab08d2e55',
        'the function takes select_for_update (space = Makerspace.objects.select_for_update().get(pk=makerspace_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/encryption/write_fence.py::reopen::save#1': (
        '901c297ab9cd56c944f47872aa9087193d5eaf8f6445d4cec899f22be826ed06',
        'the function takes select_for_update (global_fence = PiiGlobalWriteFence.objects.select_for_update().get(pk=1)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/event_reimbursements/award_workflow.py::decide::create#1': (
        'bc1979f5659bbb612c88b855e4eebefe5339b8b154df3d8fc56472b9c2a564f2',
        'the function takes select_for_update (programme = ReimbursementProgramme.objects.select_for_update().get(event=ctx.event)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/event_reimbursements/award_workflow.py::decide::create#2': (
        'bc1979f5659bbb612c88b855e4eebefe5339b8b154df3d8fc56472b9c2a564f2',
        'the function takes select_for_update (programme = ReimbursementProgramme.objects.select_for_update().get(event=ctx.event)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/event_reimbursements/claim_commands.py::receipt_override::create#1': (
        'b09c3583be1b6886d52b27ac5ddab708bd6bc28c5dd3098802bf4d13bf65fe65',
        'the function takes select_for_update (list(ReimbursementProgramme.objects.select_for_update().filter(event_id__in=event_ids).ord) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/event_reimbursements/claim_commands.py::receipt_override::create#2': (
        'b09c3583be1b6886d52b27ac5ddab708bd6bc28c5dd3098802bf4d13bf65fe65',
        'the function takes select_for_update (list(ReimbursementProgramme.objects.select_for_update().filter(event_id__in=event_ids).ord) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/event_reimbursements/claim_decisions.py::decide::create#1': (
        '284634f7832b8570a0effc010d01414e4de30d93a56676f4c75400cf06b94be1',
        'the function takes select_for_update (reservation = BudgetReservation.objects.select_for_update().get(award=award, pool=pool)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/event_reimbursements/claim_decisions.py::decide::create#2': (
        '284634f7832b8570a0effc010d01414e4de30d93a56676f4c75400cf06b94be1',
        'the function takes select_for_update (reservation = BudgetReservation.objects.select_for_update().get(award=award, pool=pool)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/event_reimbursements/claim_workflow.py::appeal::create#1': (
        '931f375c2dfce64fcb0903a7cb76afa30dca9cb98769f47e4d3fb4b6d3aaa2e4',
        'the function takes select_for_update (reservation = BudgetReservation.objects.select_for_update().get(pool=pool, award=award)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/event_reimbursements/claim_workflow.py::close_by_cancellation_locked::save#2': (
        'c940a06505625fd93aa24e56af1830139684b7e299c2b078eea4d37d7f7e0a22',
        'the function takes select_for_update (appeal = ClaimAppeal.objects.select_for_update().filter(claim=claim, resolution_at__isnull) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/event_reimbursements/claim_workflow.py::submit::create#1': (
        'cdc6fdf147cd398873e884ab6cc50a9769065df36aa9bc536099f50b4e2edb96',
        'the function takes select_for_update (EventPayoutObligation.objects.select_for_update().filter(source_kind="event_reimbursement") before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/event_reimbursements/claim_workflow.py::submit::create#2': (
        'cdc6fdf147cd398873e884ab6cc50a9769065df36aa9bc536099f50b4e2edb96',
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
        'a5d6b23a0da6e963a686a1e80ffaf3b52bf09ba301b7fd0807df82c72b7b87d9',
        'the function takes select_for_update (programme = ReimbursementProgramme.objects.select_for_update().filter(event=ctx.event).fir) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/event_reimbursements/tasks.py::sweep_admitted::save#1': (
        'b4970ddd1e34014031676d950119ab9f88a105459771b263b166c8205a721eb3',
        'the function takes select_for_update (EventSeries.objects.select_for_update().get(pk=seed.series_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/answer_derivations/lifecycle.py::date_changed_locked::save#1': (
        '864a7b98d05157d01928f24bf0c5718aa1ede13fefb23d1702cb410181384ee8',
        'the function takes select_for_update (rows = subject_model(kind).objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/answer_derivations/lifecycle.py::lock_subject_locked::save#1': (
        'fb5cfa4910dd865e42a20bb3ba3830012248e2e1b5f3f2cbf89fcc9b1ba4d828',
        'the function takes select_for_update (rows = list(EventAnswerDerivation.objects.select_for_update().filter(**subject_filter(subj) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/answer_derivations/lifecycle.py::reopen_subject_locked::save#1': (
        '9b0efdca5389258136aa79883aadcc86766aaf4a79dc38b4915d5898c4a8a41b',
        'source is resolve_subject(subject, lock=True) (lifecycle.py:145), which row-locks the subject before the derivation rows at line 146'),
    'apps/events/answer_derivations/lifecycle.py::review_date_locked::save#1': (
        '2883ae0e657e209d3eeb40c83455b79b21e1e16f23da602eaadeecdb6719e960',
        'source is resolve_subject(subject, lock=True) (lifecycle.py:27), which row-locks the subject before the derivation rows at line 28'),
    'apps/events/answer_derivations/workflow.py::insert_prepared_locked::save#1': (
        '0156e5a0a4223ad2766b1e95cbf62fbc18598c4f315acadae8b4de29fb58db9f',
        'subject_row is locked by the aggregate caller under account fences plus event locks (require_locks/require_owner_fence at lines 78-80); the quoted derivation rows are children'),
    'apps/events/attendance_confirmation.py::reply::save#1': (
        'dddb103ba5e40456d88523809870ee46dedff3a69af5ed77d06e7fd2a8130031',
        'the function takes select_for_update (row = EventAttendanceReply.objects.select_for_update().filter(registration=registration).f) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/booking_decision_service.py::_create_once::create#1': (
        '004809b342801d7c41ccab0799f9c52066b35c4c95f555e2e2ca9300e183850c',
        'the function takes select_for_update (spaces = {row.pk: row for row in BookableSpace.objects.select_for_update(nowait=True, of=() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/calendar_feed_tokens.py::issue_or_rotate::create#1': (
        '7a0b5c07a10f4055218f6eaccf3d8af72d2678db92e1dc8c9208ff07d2aea047',
        'the function takes select_for_update (User.objects.select_for_update().get(pk=user.pk)  # serialize issue and rotation per perso) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/cancellation_policy.py::set_override::get_or_create#1': (
        'b996b9a93cd0e51cd19bfbccdc17728f2e3161931802eea5163353f6faf42510',
        'the function takes select_for_update (row, _ = EventSalesSettings.objects.select_for_update().get_or_create() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/certificates/batches.py::run_chunk::save#1': (
        '9f42e9b5c487639a51838086b8a37028220a7e8980e1772ae82f8afd029dea90',
        'the function takes select_for_update (batch = CertificateIssueBatch.objects.select_for_update().get(pk=batch_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/certificates/batches.py::run_chunk::save#2': (
        '9f42e9b5c487639a51838086b8a37028220a7e8980e1772ae82f8afd029dea90',
        'the function takes select_for_update (batch = CertificateIssueBatch.objects.select_for_update().get(pk=batch_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/certificates/batches.py::run_chunk::save#3': (
        '9f42e9b5c487639a51838086b8a37028220a7e8980e1772ae82f8afd029dea90',
        'the function takes select_for_update (batch = CertificateIssueBatch.objects.select_for_update().get(pk=batch_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/certificates/clone_designs.py::copy_designs_locked::create#1': (
        '4cf1073e841469ee0506cc52401a6477d6d7fee2758b9bd60faf4be1dbcb6730',
        'call-chain proof: every caller path ends inside a lock-taking context (_duplicate_fenced <- events/services_clone.py:_duplicate_event [with fences]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/certificates/clone_designs.py::copy_designs_locked::create#2': (
        '4cf1073e841469ee0506cc52401a6477d6d7fee2758b9bd60faf4be1dbcb6730',
        'call-chain proof: every caller path ends inside a lock-taking context (_duplicate_fenced <- events/services_clone.py:_duplicate_event [with fences]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/certificates/commands.py::change_certificate::create#1': (
        'c9408fe3c36c02a9d0c5f8b0d762b5119ded48d8a0860d754aa93f9bca936c2e',
        'the function takes select_for_update (row = get_object_or_404(EventAttendanceCertificate.objects.select_for_update(), pk=certifi) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/certificates/holder.py::set_holder_name::update#1': (
        '3ffa8aa720ec686877c751b86f1eaeadf230aaf15ba29245b4f1a0c90fb063c2',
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

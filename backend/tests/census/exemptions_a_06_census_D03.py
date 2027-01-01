"""D03 per-site review, lane A (apps a-l), decision 827: exact key -> (AST fingerprint, site-specific reason)."""
EXEMPTIONS = {
    'apps/events/services_registration_admission.py::create_pending_locked::save#2': (
        '4b03a33b037ef93f3b7dea0701742b3bd758dcfdf5cfda345bdbddcd1424a087',
        'call-chain proof: every caller path ends inside a lock-taking context (_submit_identified_locked <- events/services_feedback.py:submit_identified_feedback [with write_boundary] | events/certificates/issuance.py:create_pending [with event_command] (+2 more callers)); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/services_registration_admission.py::mirror_answers_locked::save#1': (
        'e95ca9e9c41b9a62c761d30b8ddc024fdd4a0db5012acba9395ce5444930bce0',
        'call-chain proof: every caller path ends inside a lock-taking context (CanonicalRegistrationBridge.mirror_answers_locked <- persist_answer_edit_locked <- events/hackathons/admission_workflow.py:save_application [with command] | events/hackathons/admission_workflow.py:save_application [with command] | persist_answer_edit_locked...); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/services_series_lifecycle.py::cancel_series::save#1': (
        '1777ae5a87fa70ba62dea7ae77b231f2d14a6715ea7da6aafc7b1815fbc041f2',
        'the function takes select_for_update (locked = EventSeries.objects.select_for_update().get(pk=series.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/services_series_lifecycle.py::complete_series::save#1': (
        '5e47423a15283ef874ccab41fb7fc2b76eb24bfd3aa65490ccc8815b86fdcb30',
        'the function takes select_for_update (locked = EventSeries.objects.select_for_update().get(pk=series.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/services_series_lifecycle.py::publish_series::save#1': (
        '172c94cac302a2399ff66572ff28a9b6a2e9b25d49393b2a4277189d9e9905b8',
        'the function takes select_for_update (locked = EventSeries.objects.select_for_update().get(pk=series.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/services_series_lifecycle.py::publish_series::update#1': (
        '172c94cac302a2399ff66572ff28a9b6a2e9b25d49393b2a4277189d9e9905b8',
        'the function takes select_for_update (locked = EventSeries.objects.select_for_update().get(pk=series.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/services_series_templates.py::create_series::save#1': (
        '73767e9e7dade11d2b234fb78019216574fce1681fb889bdd17163356e9e68f9',
        'the function takes select_for_update (locked_space = Makerspace.objects.select_for_update().get(pk=makerspace.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/services_series_update.py::update_series::save#1': (
        'b47f9cf23d5139099d3d2d34ed0cd7d48820787115c306d58002f281c5387d2d',
        'the function takes select_for_update (locked = EventSeries.objects.select_for_update().get(pk=series.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/services_series_update.py::update_series::save#2': (
        'b47f9cf23d5139099d3d2d34ed0cd7d48820787115c306d58002f281c5387d2d',
        'the function takes select_for_update (locked = EventSeries.objects.select_for_update().get(pk=series.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/services_staff_grants.py::_clear_manual_permissions::save#1': (
        '490802cdc9c41a6adf7453e5dd903f530837b8251efa120b660b3ee897b74e04',
        'call-chain proof: every caller path ends inside a lock-taking context (events/services_staff_grants.py:update_permissions [with write_boundary]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/services_website.py::set_release_locked::save#1': (
        '440eb4f9cd2ead2f550d81a20d96837ae9d9cba3c94a698af0cdd53d3e643f8b',
        'the function takes select_for_update (page = EventPage.objects.select_for_update().filter(**owner(target)).first()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/staged_forms/assignment_workflow.py::manage::save#2': (
        'c1d89952ccbeea5bbeb9b3b84b2a64a1fc2401b279688c6c3d18d2ce82d533a9',
        'the function takes select_for_update (definition = EventStageForm.objects.select_for_update().get(pk=seed.stage_form_id, event=c) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/staged_forms/lifecycle.py::cancel_participant_locked::save#1': (
        'efaf98043e72161ce7dc6d68ce285c1ed2b7d0285ce2acdf4e72ce78f037b425',
        'the function takes select_for_update (rows = StageFormAssignment.objects.select_for_update().filter(event=subject.event,) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/staged_forms/lifecycle.py::cancel_participant_locked::save#2': (
        'efaf98043e72161ce7dc6d68ce285c1ed2b7d0285ce2acdf4e72ce78f037b425',
        'the function takes select_for_update (rows = StageFormAssignment.objects.select_for_update().filter(event=subject.event,) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/staged_forms/lifecycle.py::reconcile_participant_locked::save#1': (
        '91627036d5bf00f94fbc89e4b46e674d324967fdcfc6df20c0748dfd9c77668d',
        'the function takes select_for_update (for row in StageFormAssignment.objects.select_for_update().filter(event=subject.event,) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/staged_forms/response_workflow.py::submit_locked::create#1': (
        '8b5bc6cc57eb9ed38376cb14470176aaa9121e31635c4040e4b1df39ba9e2f8e',
        'the function takes select_for_update (attach_locked(StageFormAsset.objects.select_for_update().get(pk=ref["asset_id"]), response) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/staged_forms/response_workflow.py::submit_locked::save#1': (
        '8b5bc6cc57eb9ed38376cb14470176aaa9121e31635c4040e4b1df39ba9e2f8e',
        'the function takes select_for_update (attach_locked(StageFormAsset.objects.select_for_update().get(pk=ref["asset_id"]), response) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/staged_forms/response_workflow.py::submit_locked::save#2': (
        '8b5bc6cc57eb9ed38376cb14470176aaa9121e31635c4040e4b1df39ba9e2f8e',
        'the function takes select_for_update (attach_locked(StageFormAsset.objects.select_for_update().get(pk=ref["asset_id"]), response) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/staged_forms/stage_workflow.py::configure::save#1': (
        '1b16951927956388f96a6b2009514fd261c7d7ed0cbd42ec2ba361730625d167',
        'the function takes select_for_update (row = (EventStageForm.objects.select_for_update().get(pk=stage_form_id, event=ctx.event)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/staged_forms/stage_workflow.py::configure::save#2': (
        '1b16951927956388f96a6b2009514fd261c7d7ed0cbd42ec2ba361730625d167',
        'the function takes select_for_update (row = (EventStageForm.objects.select_for_update().get(pk=stage_form_id, event=ctx.event)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/staged_forms/stage_workflow.py::transition::save#2': (
        '286a5e508361062c2f8366da4345788d38d710348193b43184d2c0a5d0afe90a',
        'ctx.event is the Event row-locked by command() at stage_workflow.py:81 (write_boundary, services_write_boundary.py:149) before the version bump'),
    'apps/events/staged_forms/upload_workflow.py::claim_validation_locked::save#1': (
        '5fea98ca2bd2a70936d4b5f782c9c0b9aa3128f3a87cd21e55142bc4078fadb8',
        'call-chain proof: every caller path ends inside a lock-taking context (events/staged_forms/upload_jobs.py:_validate_asset [with locked_asset]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/staged_forms/upload_workflow.py::deleted_locked::save#1': (
        '4c742e1fb280fd789218716d61cac1369e9da4e00a245d959eaf17b3f670e882',
        'call-chain proof: every caller path ends inside a lock-taking context (events/staged_forms/retention.py:_cleanup_receipt [with locked_asset]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/staged_forms/upload_workflow.py::finish_validation_locked::save#1': (
        '334ff73e924a9b7ea5f2261c86fa820718aeb4dce79f7c0c873a57eec930fe13',
        'call-chain proof: every caller path ends inside a lock-taking context (events/staged_forms/upload_jobs.py:_validate_asset [with locked_asset]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/submissions/admission_reopen.py::reopen_submission_locked::save#1': (
        '0da8cdca295b21c60826e1fe9ec4a2020faf16cece2d242f48976917d6356dcb',
        'call-chain proof: every caller path ends inside a lock-taking context (events/hackathons/team_moderation.py:reopen [with command]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/submissions/admission_reopen.py::reopen_submission_locked::save#2': (
        '0da8cdca295b21c60826e1fe9ec4a2020faf16cece2d242f48976917d6356dcb',
        'call-chain proof: every caller path ends inside a lock-taking context (events/hackathons/team_moderation.py:reopen [with command]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/submissions/asset_jobs.py::AssetJob.edit::save#1': (
        '46f4f88b4846cbb9e492fd495840a84ca8d49160600a07bd8ed61669ee423bbd',
        'the function takes select_for_update (asset = model_for(self.participant).objects.select_for_update().get(pk=self.asset_id, even) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/asset_jobs.py::AssetJob.edit::save#2': (
        '46f4f88b4846cbb9e492fd495840a84ca8d49160600a07bd8ed61669ee423bbd',
        'the function takes select_for_update (asset = model_for(self.participant).objects.select_for_update().get(pk=self.asset_id, even) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/asset_workflow.py::asset_command::save#1': (
        '596ed1d4fa55595ca962243689476d56d4a9397a0a1c97ddc78ba35e2fbecfb3',
        'the function takes select_for_update (asset = cls.objects.select_for_update().filter(pk=asset_id, event_id=event_id, **owner).fi) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/asset_workflow.py::asset_command::update#1': (
        '596ed1d4fa55595ca962243689476d56d4a9397a0a1c97ddc78ba35e2fbecfb3',
        'the function takes select_for_update (asset = cls.objects.select_for_update().filter(pk=asset_id, event_id=event_id, **owner).fi) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/cleanup_schedule.py::enqueue_abandoned_locked::get_or_create#1': (
        '904ce1eddc9d4e32b160af83b7cb938ee5c5d53e631a269d8acaa68afb04cc9f',
        'call-chain proof: every caller path ends inside a lock-taking context (events/tasks_assets.py:sweep_asset_retention_task [with _retention_event]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/submissions/cleanup_schedule.py::enqueue_abandoned_locked::save#1': (
        '904ce1eddc9d4e32b160af83b7cb938ee5c5d53e631a269d8acaa68afb04cc9f',
        'call-chain proof: every caller path ends inside a lock-taking context (events/tasks_assets.py:sweep_asset_retention_task [with _retention_event]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/submissions/cleanup_schedule.py::enqueue_abandoned_locked::save#2': (
        '904ce1eddc9d4e32b160af83b7cb938ee5c5d53e631a269d8acaa68afb04cc9f',
        'call-chain proof: every caller path ends inside a lock-taking context (events/tasks_assets.py:sweep_asset_retention_task [with _retention_event]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/submissions/cleanup_schedule.py::rebuild_cleanup_work_locked::get_or_create#1': (
        'cf274bb50637c6a16844a35cccc4e4e2f931cb5f2e2faa06df951324c46a981d',
        'call-chain proof: every caller path ends inside a lock-taking context (events/tasks_assets.py:sweep_asset_retention_task [with _retention_event]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/submissions/deadlines.py::lock_event_submissions::save#1': (
        'a32a3a66fcfb5c24f875979798ec6b367aaa482a06f4fea72bb81788dca6744d',
        'the function takes select_for_update (project = HackathonSubmission.objects.select_for_update().get(pk=identity, event_id=event_) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/gallery_consent_workflow.py::grant.run::create#1': (
        '3cde92cd7c0ee60b0de55b219864f2b854b1f403d2997fbd4e6f48ca1168b3fd',
        'the function takes select_for_update (row = GalleryConsent.objects.select_for_update().filter(event=event, team_id=team_id).firs) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/gallery_consent_workflow.py::grant.run::save#1': (
        '3cde92cd7c0ee60b0de55b219864f2b854b1f403d2997fbd4e6f48ca1168b3fd',
        'the function takes select_for_update (row = GalleryConsent.objects.select_for_update().filter(event=event, team_id=team_id).firs) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/gallery_consent_workflow.py::grant.run::save#2': (
        '3cde92cd7c0ee60b0de55b219864f2b854b1f403d2997fbd4e6f48ca1168b3fd',
        'the function takes select_for_update (row = GalleryConsent.objects.select_for_update().filter(event=event, team_id=team_id).firs) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/gallery_consent_workflow.py::withdraw.run::save#1': (
        'ceb1d821225ca789a444099d7a31cce2f8135ba952d092ad40d87591e01dcd3c',
        'the function takes select_for_update (row = GalleryConsent.objects.select_for_update().filter(event=event, team_id=team_id).firs) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/gallery_consent_workflow.py::withdraw.run::save#2': (
        'ceb1d821225ca789a444099d7a31cce2f8135ba952d092ad40d87591e01dcd3c',
        'the function takes select_for_update (row = GalleryConsent.objects.select_for_update().filter(event=event, team_id=team_id).firs) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/gallery_workflow.py::amend.run::save#1': (
        'd1fb968f2e16f2b075a9bbe767907d4b556b6dc4ebc16259bcf00efadf7fadb4',
        'the function takes select_for_update (publication = GalleryPublication.objects.select_for_update().filter(event=event).first()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/gallery_workflow.py::amend.run::save#2': (
        'd1fb968f2e16f2b075a9bbe767907d4b556b6dc4ebc16259bcf00efadf7fadb4',
        'the function takes select_for_update (publication = GalleryPublication.objects.select_for_update().filter(event=event).first()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/gallery_workflow.py::correct_result.run::save#1': (
        'ccf2458c794f85ebf472eb717707744fe553419d53513eaafacdf1530d9fe18c',
        'the function takes select_for_update (publication = GalleryPublication.objects.select_for_update().filter(event=event).first()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/integrity_jobs.py::run_check::save#1': (
        'b47c490f1fe2e89c2d56b665749f3b3fb625e56d968e52d7ebf01fc947fc42e3',
        'the function takes select_for_update (row = SubmissionIntegrityCheck.objects.select_for_update().get(pk=check.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/moderation.py::reinstate::save#1': (
        'd1c260ecdc7176bdfb74d74fc884457f9fdedf07dee0a352cd222366543d09f0',
        'the function takes select_for_update (project = HackathonSubmission.objects.select_for_update().filter(pk=submission_id, event_i) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/moderation.py::triage::save#1': (
        'dbfd44854c99257a5ba75b0a281d1f1eb2a5aa563a4435f3d86262405f64ba93',
        'the function takes select_for_update (project = HackathonSubmission.objects.select_for_update().filter(pk=submission_id, event_i) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/retention.py::expire_locked::get_or_create#1': (
        '799118032922c6d4fd7328e959f6967b0f5b69ff4cb4a2191ba2c27208065836',
        'the function takes select_for_update (rows = cls.objects.select_for_update().filter(event=event, expires_at__lte=at, expired_at_) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/retention.py::expire_locked::save#1': (
        '799118032922c6d4fd7328e959f6967b0f5b69ff4cb4a2191ba2c27208065836',
        'the function takes select_for_update (rows = cls.objects.select_for_update().filter(event=event, expires_at__lte=at, expired_at_) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/retention.py::expire_locked::save#2': (
        '799118032922c6d4fd7328e959f6967b0f5b69ff4cb4a2191ba2c27208065836',
        'the function takes select_for_update (rows = cls.objects.select_for_update().filter(event=event, expires_at__lte=at, expired_at_) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/retention_jobs.py::cleanup_asset::get_or_create#1': (
        'fb4fcec2b08bc4132e37b208ca06f534b3bf449fc4a53d8fbebc1b4e7b7f734b',
        'the function takes select_for_update (asset = model.objects.select_for_update().get(pk=asset_id, event=event)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/stage_config.py::sync_after_save::save#1': (
        '8ebd57765f1653babdc756fc4e411d263a3d4f4b8f728b3e3e4450ad7f7afc2b',
        'call-chain proof: every caller path ends inside a lock-taking context (events/hackathons/admission_config.py:update [with command]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/submissions/stage_service.py::_mirror::save#1': (
        '9ab96abba1410935d51bba2dd899a765cd4527d78dfe166f89e6bd1c52fb1ee5',
        'call-chain proof: every caller path ends inside a lock-taking context (events/submissions/stage_service.py:replace [with locked]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/submissions/stage_service.py::replace::save#1': (
        '41152b1d3f4c96801e5340ac667afebb9f7f1d77cbbe1c5a4c3e2ca9771efd10',
        'the function takes select_for_update (config = HackathonConfig.objects.select_for_update().get(event=ctx.event)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/stage_service.py::replace::save#2': (
        '41152b1d3f4c96801e5340ac667afebb9f7f1d77cbbe1c5a4c3e2ca9771efd10',
        'the function takes select_for_update (config = HackathonConfig.objects.select_for_update().get(event=ctx.event)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/stage_staff.py::bulk_triage::save#1': (
        'c5ca539da4550f68eb3e4ed4d6f68cadfc069afc1b7e4e6ea98dc237d0b083fd',
        'the function takes select_for_update (projects = list(HackathonSubmission.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/stage_submit.py::record::get_or_create#1': (
        'ddaa3815d493d266e81f2383a8fce8f98cfbfcbf415357d9d568e5764ee0aedc',
        'the function takes select_for_update (row, created = SubmissionStageEntry.objects.select_for_update().get_or_create(submission=p) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/stage_submit.py::record::save#1': (
        'ddaa3815d493d266e81f2383a8fce8f98cfbfcbf415357d9d568e5764ee0aedc',
        'the function takes select_for_update (row, created = SubmissionStageEntry.objects.select_for_update().get_or_create(submission=p) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/stage_triage.py::reinstate_locked::save#1': (
        'fa8897acad0ebfc7ce69918bc6d95985f9a2b0e9e11294ee82a6a6e1fe0792d9',
        'call-chain proof: every caller path ends inside a lock-taking context (events/submissions/moderation.py:reinstate [with locked]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/submissions/workflow.py::_snapshot::create#1': (
        'ce3f6d631101980685ca6587df779b780410a4799c18e75f346c3f09cc0334b0',
        'the function takes select_for_update (assets = list(project.assets.select_for_update().filter(pk__in=project.asset_ids).order_by) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/workflow.py::_snapshot::create#2': (
        'ce3f6d631101980685ca6587df779b780410a4799c18e75f346c3f09cc0334b0',
        'the function takes select_for_update (assets = list(project.assets.select_for_update().filter(pk__in=project.asset_ids).order_by) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/workflow.py::_snapshot::create#3': (
        'ce3f6d631101980685ca6587df779b780410a4799c18e75f346c3f09cc0334b0',
        'the function takes select_for_update (assets = list(project.assets.select_for_update().filter(pk__in=project.asset_ids).order_by) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/workflow.py::_snapshot::create#4': (
        'ce3f6d631101980685ca6587df779b780410a4799c18e75f346c3f09cc0334b0',
        'the function takes select_for_update (assets = list(project.assets.select_for_update().filter(pk__in=project.asset_ids).order_by) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/workflow.py::_snapshot::create#5': (
        'ce3f6d631101980685ca6587df779b780410a4799c18e75f346c3f09cc0334b0',
        'the function takes select_for_update (assets = list(project.assets.select_for_update().filter(pk__in=project.asset_ids).order_by) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/workflow.py::command::save#1': (
        'c1c7e424484324c1e59ae37e852ce7382c4eda0d037b69bbe69baf3fa6c307a5',
        'the function takes select_for_update (project = HackathonSubmission.objects.select_for_update().get(pk=project.pk, event_id=even) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/submissions/workflow.py::transition_review_locked::save#1': (
        '4e96ac3280ab3bf2bfb7d3e7bee25337a6366a164e8ddbc56b96db2ccc29e698',
        'the function takes select_for_update (project = HackathonSubmission.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/transfer_closing.py::close_waiting_offer::save#1': (
        'b143fce950020376a5b1f659a997dad1112c0fc7a907a06a303deacc93a447b0',
        'the callers hold the event write boundary and the locked registration; the pending transfer is locked with lock_audited_rows before the write, so a concurrent accept or offer waits and re-reads the status'),
    'apps/events/transfers.py::_accept::save#1': (
        'a8f4eda5fefbf0cf518a2d1e432e8f0b9112697c224af7443718a16c5610f2cc',
        'the function takes select_for_update (transfer = EventTicketTransfer.objects.select_for_update().get(pk=transfer_id, registratio) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/transfers.py::offer_transfer_once::create#1': (
        '3efcceb53c1d9ec3da14845e887a0e25c937584aa35594a20b8d2565eb12837a',
        'the function takes select_for_update (row = EventRegistration.objects.select_for_update().select_related("event__makerspace").ge) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/venue_fees.py::configure::save#1': (
        '37947e70428ed518982d755e307b0a679d165b6b2682d9c1513f0c71532a3c05',
        'the function takes select_for_update (fee = EventVenueFee.objects.select_for_update().filter(event=event).first()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/views_participation.py::ParticipationSettingsView.patch::get_or_create#1': (
        'f50ff5aa2d623472c0bd5fdffcc2c420546cbe7ad5bcd42d38498a3cca118d2c',
        'the function takes select_for_update (row, _ = EventParticipationSettings.objects.select_for_update().get_or_create() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/views_participation.py::ParticipationSettingsView.patch::save#1': (
        'f50ff5aa2d623472c0bd5fdffcc2c420546cbe7ad5bcd42d38498a3cca118d2c',
        'the function takes select_for_update (row, _ = EventParticipationSettings.objects.select_for_update().get_or_create() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/views_ticketing_staff.py::EventSalesSettingsView.put::get_or_create#1': (
        '1ebb896962576aa60943568b6f42cc842f32cee5c539bda3af29b4dcd6034ae4',
        'the function takes select_for_update (row, _ = EventSalesSettings.objects.select_for_update().get_or_create() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/website_copy.py::copy_page::create#1': (
        '2caf434ac25b8102ba7eda055976e18bea246f55fb8dc3153ef2ea4086ad172b',
        'the function takes select_for_update (original = EventPage.objects.select_for_update().get(pk=original.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/website_delays.py::set_delay::save#1': (
        '111acdd1dadfaca2f9c524c61bf948d348348fd8a8a0f1be93a93e73e7b53819',
        'the function takes select_for_update (page = EventPage.objects.select_for_update().filter(**owner(target)).first()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/website_delays.py::set_delay::save#2': (
        '111acdd1dadfaca2f9c524c61bf948d348348fd8a8a0f1be93a93e73e7b53819',
        'the function takes select_for_update (page = EventPage.objects.select_for_update().filter(**owner(target)).first()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/website_sections.py::reconcile_sections::create#1': (
        '11c50a931195e6badb358f8b6ddd628744f96233d161b3b757adb5185c06e1e7',
        'the function takes select_for_update (existing = {row.slug: row for row in page.sections.select_for_update()}) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/website_sections.py::reconcile_sections::save#1': (
        '11c50a931195e6badb358f8b6ddd628744f96233d161b3b757adb5185c06e1e7',
        'the function takes select_for_update (existing = {row.slug: row for row in page.sections.select_for_update()}) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/website_sections.py::reconcile_sections::save#2': (
        '11c50a931195e6badb358f8b6ddd628744f96233d161b3b757adb5185c06e1e7',
        'the function takes select_for_update (existing = {row.slug: row for row in page.sections.select_for_update()}) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/evidence/abandoned_upload_state.py::_reserve::create#1': (
        '53cda88e1ff7305562516e9dff09a32d4d6ab40a701b33ad971607dc93e5a00d',
        "EvidenceAbandonedUploadReceipt is unique on object_key; the create runs in a savepoint and a concurrent creator's IntegrityError re-reads and verifies the winner's receipt"),
    'apps/evidence/abandoned_upload_state.py::claim::create#1': (
        '329b8b0d71d055439ed99009f92558779c8a1396ba9e2f3d42005bc77e25319f',
        '_lock (evidence row and state) inside transaction.atomic before the CLEANING claim is written; a live competing claim is never stolen and the state row is unique per evidence'),
    'apps/evidence/abandoned_upload_state.py::claim::save#1': (
        '329b8b0d71d055439ed99009f92558779c8a1396ba9e2f3d42005bc77e25319f',
        '_lock (evidence row and state) inside transaction.atomic before the CLEANING claim is written; a live competing claim is never stolen and the state row is unique per evidence'),
    'apps/evidence/consumption.py::mark_consumed::update#1': (
        'a2fb259bb5bf11246ae3dcebd7fd90007146c7229a5faede83ecbd1a3a595ac6',
        "asserts it runs in the caller's atomic block, takes select_for_update on the EvidencePhoto row, and performs a one-way conditional UPDATE guarded by consumption_state__in CONSUMABLE_STATES"),
    'apps/evidence/finalization.py::_claim::get_or_create#1': (
        '599b977b7290556565456f17a81982637c0c61f1c64db0209f8e39f7ef20f888',
        'EvidencePhoto and EvidenceUploadFinalization taken select_for_update inside transaction.atomic; the PROMOTING claim token is written only after the status check under the lock'),
    'apps/evidence/finalization.py::charge_storage_once::get_or_create#1': (
        '9be881ae513bef6e0ff8a47a84084bc7cf6b7645c334ca23f5ef5c9f6a482c4a',
        'Makerspace(no_key), EvidencePhoto and EvidenceUploadFinalization taken select_for_update inside transaction.atomic; quota_charged is checked and set under that lock so the charge happens once'),
    'apps/evidence/retention_policy.py::update_policy::create#1': (
        '641f356c98c1d2105a0606afb88fcfdddbe3a386ff029dbdd5116a700c136bbf',
        'Makerspace and EvidenceRetentionPolicy rows taken select_for_update inside transaction.atomic; the new policy is derived from the locked snapshot'),
    'apps/evidence/services_retention.py::_claim::get_or_create#1': (
        '70b994f643283c288765766e8d9b1ec118037ace8538e7320232c72b10eee4f1',
        'EvidencePhoto, finalization and retention state rows taken select_for_update inside transaction.atomic; live claims are never stolen'),
    'apps/evidence/services_upload.py::issue_upload::create#1': (
        'c3a259467d1f97d0357e691ae20a88eec65008e2df4eeb8de9146affd791286d',
        'Makerspace row select_for_update(no_key) inside transaction.atomic around the storage reservation and the insert of a brand-new EvidencePhoto row'),
    'apps/hardware_requests/contextual_equipment_execution.py::_create_pending::create#1': (
        '928871404e286eab8f98793f489583fa4a65a42dbcbb4ef8c7c98d787e511cea',
        'the function takes select_for_update (maker = Makerspace.objects.select_for_update(nowait=True, no_key=True, of=("self",)).filte) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/hardware_requests/direct_loan_returns.py::return_direct_loan::create#1': ('ba3702794bf9e8bb25656c0d9dc89700c895065afe88ace696362b32579eee64', 'The makerspace and loan locks cover evidence attachment, exact resolution and the append-only scan with capture provenance.'),
    'apps/hardware_requests/direct_loan_return_details.py::apply_asset_outcomes::save#2': ('57267ddb1b9f002999b8562f53c86acc201d6073c29c62f3d085a9a9fdfcf49d', 'Asset rows are locked and restricted to issued units of this loan, tenant and item before returning the validated quantity.'),
    'apps/hardware_requests/direct_loan_return_details.py::release_resolved_holds::save#1': ('9bf9fba444ca98b2cc7a74861a3f820186bab4c4720e3e840359581916be7a44', 'The direct return owns the locked loan and request and removes QR holds for units or product lines resolved in the same transaction.'),
}

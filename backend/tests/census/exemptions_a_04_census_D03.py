"""D03 per-site review, lane A (apps a-l), decision 827: exact key -> (AST fingerprint, site-specific reason)."""
EXEMPTIONS = {
    'apps/events/certificates/library_capture.py::capture::create#3': (
        '4122d2b43799fc37a6c7d8aebf0b278ce6f96f4bca0eefb89ca3624c29e333b6',
        'the function takes select_for_update (receipt = Command.objects.select_for_update().filter(makerspace=space, operation_id=operat) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/certificates/library_capture.py::capture::create#4': (
        '4122d2b43799fc37a6c7d8aebf0b278ce6f96f4bca0eefb89ca3624c29e333b6',
        'the function takes select_for_update (receipt = Command.objects.select_for_update().filter(makerspace=space, operation_id=operat) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/certificates/preparation.py::save_prepared::save#1': (
        '5a7025ccd8a7e4224ae2bfefffe7ec6374e9dc1279c7a6072f0716d753e12b13',
        'call-chain proof: every caller path ends inside a lock-taking context (create_for_subject_locked <- events/certificates/batches.py:run_chunk [with event_command] | events/certificates/commands.py:change_certificate [with event_command] (+3 more callers)); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/certificates/print_claims.py::claim::save#1': (
        '721ef3493cc7ab4919fbd98983dad66673ba911418e6a8521336a61df93ee853',
        'the function takes select_for_update (row = BadgePrintJob.objects.select_for_update().get(pk=job.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/certificates/print_claims.py::fail::save#1': (
        'b8f828db05b46212c73deefa58dac74b8a442c0d5c5af609400cfa47aa331597',
        'the function takes select_for_update (row = BadgePrintJob.objects.select_for_update().get(pk=job.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/certificates/print_claims.py::finish::save#1': (
        '5c1ac3c5ee3573a6eb23e2583b8fdf1e18122c3bf9087080a69ba301dcc9bb8f',
        'the function takes select_for_update (row = BadgePrintJob.objects.select_for_update().get(pk=job.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/certificates/print_claims.py::reserve_pdf::save#1': (
        'c690d59526c0f1419a61b9024c59b3f9c32566f0794fef624157668aee03f096',
        'the function takes select_for_update (row = BadgePrintJob.objects.select_for_update().get(pk=job.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/certificates/print_workflow.py::create::create#1': (
        'a84c1735e86627c72c26d20cc31e3537c9da05456e7e196be8867263481e3f13',
        'the function takes select_for_update (rows = list(EventRegistration.objects.select_for_update().filter(event=event, pk__in=regis) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/certificates/print_workflow.py::create::create#2': (
        'a84c1735e86627c72c26d20cc31e3537c9da05456e7e196be8867263481e3f13',
        'the function takes select_for_update (rows = list(EventRegistration.objects.select_for_update().filter(event=event, pk__in=regis) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/certificates/publication.py::set_policy::create#1': (
        'fde9bd96a4d743ab580cc1063ebf0f7371718d53c896c37a243db1af154b20bf',
        'the function takes select_for_update (certificates = list(EventAttendanceCertificate.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/certificates/publication.py::set_policy::save#1': (
        'fde9bd96a4d743ab580cc1063ebf0f7371718d53c896c37a243db1af154b20bf',
        'event_command (publication.py:27) row-locks the Event; the only other writer of EventCertificatePublicationPolicy (signatory_commands.set_approval_required) also takes _locked(event) plus select_for_update on the policy row (signatory_commands.py:94-97), so both serialise on the Event'),
    'apps/events/certificates/publication.py::set_policy::update#1': (
        'fde9bd96a4d743ab580cc1063ebf0f7371718d53c896c37a243db1af154b20bf',
        'the function takes select_for_update (certificates = list(EventAttendanceCertificate.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/certificates/seed_installation.py::install_to_event::create#1': (
        'a4a8875f6132101dd4b215e97c96fd6e03de4f6c37c1c83ac79fc6f6937c38fc',
        'created inside the first event_command block (seed_installation.py:64-75), which row-locks the Event before the body; the quoted select_for_update at line 80 belongs to a later block that promotes the artwork'),
    'apps/events/certificates/seed_installation.py::install_to_event::create#2': (
        'a4a8875f6132101dd4b215e97c96fd6e03de4f6c37c1c83ac79fc6f6937c38fc',
        'created inside the final event_command block (line 92), which row-locks the Event before the body; the quoted artwork lock is from an earlier block'),
    'apps/events/certificates/seed_installation.py::install_to_event::create#3': (
        'a4a8875f6132101dd4b215e97c96fd6e03de4f6c37c1c83ac79fc6f6937c38fc',
        'created inside the final event_command block (line 92), which row-locks the Event before the body; the quoted artwork lock is from an earlier block'),
    'apps/events/certificates/seed_installation.py::install_to_event::create#4': (
        'a4a8875f6132101dd4b215e97c96fd6e03de4f6c37c1c83ac79fc6f6937c38fc',
        'created inside the final event_command block (line 92), which row-locks the Event before the body; the quoted artwork lock is from an earlier block'),
    'apps/events/certificates/signatory_commands.py::save_signatory::save#1': (
        'b6a48beb1f952a2a216d1748e615603ac3569fb4478620bc92cdbbc46e965070',
        'the function takes select_for_update (row = EventCertificateSignatory.objects.select_for_update().filter(event=event, slot=slot)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/certificates/signatory_commands.py::set_approval_required::get_or_create#1': (
        '5041f4a58a4370cf53c28cd26053b180e65c33969fef5541264853c5450304ee',
        'the function takes select_for_update (policy, created = EventCertificatePublicationPolicy.objects.select_for_update().get_or_cre) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/checkin_lists.py::reorder::save#1': (
        'e4d86ef8100066887baf5349be9592f87a30c0befed5c1bb3967c2e7cd9e3cbd',
        'the function takes select_for_update (rows = {row.pk: row for row in EventCheckInList.objects.select_for_update().filter(event=e) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/checkin_lists.py::scan::create#1': (
        'b94f073c71bf4b5fcfde4c4b408f5dfab5b66c7de20cae9c880c236a16ecc3f2',
        'the function takes select_for_update (row = get_object_or_404(EventCheckInList.objects.select_for_update(), pk=list_id, event=ev) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/checkin_lists.py::scan::create#2': (
        'b94f073c71bf4b5fcfde4c4b408f5dfab5b66c7de20cae9c880c236a16ecc3f2',
        'the function takes select_for_update (row = get_object_or_404(EventCheckInList.objects.select_for_update(), pk=list_id, event=ev) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/checkin_lists.py::update::save#1': (
        '1c0098d172c609749f50222b3e4172642c36a4cf931d687ab16be2f22c635b9c',
        'the function takes select_for_update (row = get_object_or_404(EventCheckInList.objects.select_for_update(), pk=list_id, event=ev) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/checkin_lists.py::update::save#2': (
        '1c0098d172c609749f50222b3e4172642c36a4cf931d687ab16be2f22c635b9c',
        'the function takes select_for_update (row = get_object_or_404(EventCheckInList.objects.select_for_update(), pk=list_id, event=ev) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/contracts/clone_registration.py::copy_programme_locked::create#1': (
        'f3e8e96dd9e72e75f6b674a86a8f602393ec5dc8ad1692bbcde8569deaa29898',
        'call-chain proof: every caller path ends inside a lock-taking context (_duplicate_fenced <- events/services_clone.py:_duplicate_event [with fences]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/contributions/crew_workflow.py::decide::save#1': (
        '1a5db0fd2352cc294056e38eb09c752a3deb0e6680bf15ff3113cf78a6e0c0c0',
        'the function takes select_for_update (crew = get_object_or_404(EventCrewMember.objects.select_for_update(), pk=crew_id, event=ev) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/contributions/crew_workflow.py::end::save#1': (
        '221037b861184889ec7a67c6c87fa8313af2ae6b0d479116f545e25a8fd1991c',
        'the function takes select_for_update (crew = get_object_or_404(EventCrewMember.objects.select_for_update(), pk=crew_id, event=ev) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/contributions/crew_workflow.py::reorder::save#1': (
        '726d85489028a0133cb3fe7b1e40ed869029890aa69458b8970250be8c1c7a56',
        'the function takes select_for_update (rows = {row.pk: row for row in EventCrewMember.objects.select_for_update().filter(event=ev) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/contributions/crew_workflow.py::update::save#1': (
        'fee32c1bcdccd420b84f30cf819c29533b9b84d8efa5618bbe1fb03485b240ed',
        'the function takes select_for_update (crew = get_object_or_404(EventCrewMember.objects.select_for_update(), pk=crew_id, event=ev) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/contributions/grant_sources.py::manual_changed::create#1': (
        'f62c18601a8b809a48db86e7479819dff5d26e097d5adbff4e4e33a5a0feef0b',
        'call-chain proof: every caller path ends inside a lock-taking context (_clear_manual_permissions <- events/services_staff_grants.py:update_permissions [with write_boundary] | events/services_staff_grants.py:revoke_grant [with write_boundary]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/contributions/management_workflow.py::save_posting.mutate::save#1': (
        '0a35c48cc8d354f91308ae117c3898dc9c726dbe312d2e77246757a0d301ef3f',
        'the function takes select_for_update (row = get_object_or_404(EventRolePosting.objects.select_for_update(), pk=posting_id, event) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/contributions/management_workflow.py::save_role.mutate::save#1': (
        '1e1a8939366df56cf2bbd2db155c43ef473cd766cb6e6a2138ab58529ca15109',
        'the function takes select_for_update (row = get_object_or_404(EventRoleAssignment.objects.select_for_update(), pk=assignment_id,) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/contributions/management_workflow.py::save_shift.mutate::save#1': (
        'b170c83c8d0adb0d9fe3ba190bca97c9ae0becc2cf73a95b340aea6cc301a2e5',
        'the function takes select_for_update (row = get_object_or_404(EventShift.objects.select_for_update(), pk=shift_id, event=event) ) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/contributions/notifications.py::deliver_one::save#1': (
        '85452868387c6575c663d3a504747714d570238d916881d9f61b5b2e6facbb09',
        'the function takes select_for_update (event = Event.objects.select_for_update().get(pk=seed.event_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/contributions/role_workflow.py::apply.mutate::save#1': (
        'b7d89deb659b134d8b0f2472c2f8c2680ab5e9b7df71dec4e5d87a130468a2ad',
        'the function takes select_for_update (locked = EventRolePosting.objects.select_for_update().get(pk=posting_id, event=event)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/credentials/workflow.py::command::create#1': (
        '545cccf87e032f7c8b40f798196d1a30b45a563134cf926c13f9482b5658faaa',
        'the function takes select_for_update (registration = EventRegistration.objects.select_for_update().get(pk=registration_id, event) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/credentials/workflow.py::revoke_locked::save#1': (
        '11b28e64ac06d82e17e303a52eb6211417cc1d030f9ded6b4d32ab5d48ab7e82',
        'the function takes select_for_update (rows = EventRegistrationCredential.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/embed_policy.py::save_policy::get_or_create#1': (
        '8cda808eda4773d86914205ff61b468fadafbb03d4a8406478ba1dbd99363d26',
        'the function takes select_for_update (policy, _ = EventEmbedPolicy.objects.select_for_update().get_or_create(makerspace=space)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/equipment_window.py::set_return_hours::save#1': (
        '3dc8d35aae1264a55b3c096cf0203526400220e0660277643bfc231768c482b1',
        'the function takes select_for_update (locked = Event.objects.select_for_update(of=("self",)).get(pk=event.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/feedback_modes.py::submit_member_feedback::create#1': (
        'abf795c984014677cf05be4252b1474916d8be0503bcc8462001ec7235634823',
        'the function takes select_for_update (rows = EventRegistration.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/admission_cohorts.py::invalidate_locked::save#1': (
        '11adc43164cc2a688fb0f0a7b259ccf884d935b406b09390ab84fe75668eda79',
        'cohort runs inside command()/write_boundary, which row-locks the Event (events/services_write_boundary.py:149) and calls lock_domain_parents (hackathons/admission_transactions.py:172,261-271) so every HackathonTeam and HackathonApplicationCohort of the event is locked before any write; the application lock quoted by the generated reason is not what serialises this row'),
    'apps/events/hackathons/admission_cohorts.py::invalidate_locked::save#2': (
        '11adc43164cc2a688fb0f0a7b259ccf884d935b406b09390ab84fe75668eda79',
        'the function takes select_for_update (for app in cohort.applications.select_for_update().order_by("pk"):) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/admission_cohorts.py::reopen_locked::save#1': (
        '5aa53673d6b427c4c5d6794cc49281c82818d31d63545f62eb1d727d9d8f471b',
        'the function takes select_for_update (for app in cohort.applications.select_for_update().order_by("pk"):) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/admission_cohorts.py::reopen_locked::save#2': (
        '5aa53673d6b427c4c5d6794cc49281c82818d31d63545f62eb1d727d9d8f471b',
        'cohort runs inside command()/write_boundary, which row-locks the Event (events/services_write_boundary.py:149) and calls lock_domain_parents (hackathons/admission_transactions.py:172,261-271) so every HackathonTeam and HackathonApplicationCohort of the event is locked before any write; the application lock quoted by the generated reason is not what serialises this row'),
    'apps/events/hackathons/admission_cohorts.py::seal_locked::create#1': (
        'a5c8f52b9fd6b917a011423a7b7a42c3ec96b1c9fbf614beb6fd3a6a39d43208',
        'call-chain proof: every caller path ends inside a lock-taking context (events/hackathons/team_lifecycle.py:lock [with command]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/hackathons/admission_cohorts.py::seal_locked::create#2': (
        'a5c8f52b9fd6b917a011423a7b7a42c3ec96b1c9fbf614beb6fd3a6a39d43208',
        'call-chain proof: every caller path ends inside a lock-taking context (events/hackathons/team_lifecycle.py:lock [with command]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/hackathons/admission_cohorts.py::seal_locked::save#1': (
        'a5c8f52b9fd6b917a011423a7b7a42c3ec96b1c9fbf614beb6fd3a6a39d43208',
        'call-chain proof: every caller path ends inside a lock-taking context (events/hackathons/team_lifecycle.py:lock [with command]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/hackathons/admission_cohorts.py::seal_locked::save#2': (
        'a5c8f52b9fd6b917a011423a7b7a42c3ec96b1c9fbf614beb6fd3a6a39d43208',
        'call-chain proof: every caller path ends inside a lock-taking context (events/hackathons/team_lifecycle.py:lock [with command]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/hackathons/admission_cohorts.py::seal_locked::save#3': (
        'a5c8f52b9fd6b917a011423a7b7a42c3ec96b1c9fbf614beb6fd3a6a39d43208',
        'call-chain proof: every caller path ends inside a lock-taking context (events/hackathons/team_lifecycle.py:lock [with command]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/hackathons/admission_dates.py::review_date::save#1': (
        '949db8a99b80c78154a4dc14201a073d55cc4d6a05798a88d54aa02176ee4a43',
        'the function takes select_for_update (app = get_object_or_404(HackathonApplication.objects.select_for_update(), event=ctx.event,) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/admission_decisions.py::auto_release_locked::save#1': (
        '9b9ec2f2dd02a9f0f727162239ad15a88844e37250ffcdfbc89802b63b99f4f5',
        'call-chain proof: every caller path ends inside a lock-taking context (events/hackathons/admission_workflow.py:save_application [with command]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/hackathons/admission_decisions.py::finish_batch::save#1': (
        'ecc3c02f16db7fe21be5fb648b2840ba8605f7f282027cd41bb91f39aef10454',
        'the function takes select_for_update (batch = get_object_or_404(ApplicationDecisionBatch.objects.select_for_update(), event=ctx.) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/admission_decisions.py::finish_batch::save#2': (
        'ecc3c02f16db7fe21be5fb648b2840ba8605f7f282027cd41bb91f39aef10454',
        'the function takes select_for_update (batch = get_object_or_404(ApplicationDecisionBatch.objects.select_for_update(), event=ctx.) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/admission_editing.py::persist_answer_edit_locked::save#1': (
        'a2da5e117e570f8b6b8e1006df4bf0c3c6a15d109ee6e1476e33b36d3aa5dbee',
        'call-chain proof: every caller path ends inside a lock-taking context (events/hackathons/admission_workflow.py:save_application [with command]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/hackathons/admission_lifecycle.py::attendance_changed_locked::save#1': (
        '2a1f889f4200680ae87cb2b1c23749243b43bdd2c3422a1c1fb933fcd3f419d7',
        'version bump of an application read without its own lock; runs inside command()/write_boundary, which row-locks the Event (events/services_write_boundary.py:149) and calls lock_domain_parents (hackathons/admission_transactions.py:172,261-271) so every HackathonTeam and HackathonApplicationCohort of the event is locked before any write; the application lock quoted by the generated reason is not what serialises this row'),
    'apps/events/hackathons/admission_lifecycle.py::attendance_changed_locked::save#2': (
        '2a1f889f4200680ae87cb2b1c23749243b43bdd2c3422a1c1fb933fcd3f419d7',
        'the function takes select_for_update (for team in HackathonTeam.objects.select_for_update().filter(pk__in=team_ids).order_by("pk) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/admission_lifecycle.py::cancel_event_locked::save#1': (
        '4e9b5ce758268867d3f4360dfc581310f9df63555d434050566c6746128fceb3',
        'the function takes select_for_update (for app in HackathonApplication.objects.select_for_update().filter(event=event,) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/admission_lifecycle.py::cancel_event_locked::save#2': (
        '4e9b5ce758268867d3f4360dfc581310f9df63555d434050566c6746128fceb3',
        'cohort runs inside command()/write_boundary, which row-locks the Event (events/services_write_boundary.py:149) and calls lock_domain_parents (hackathons/admission_transactions.py:172,261-271) so every HackathonTeam and HackathonApplicationCohort of the event is locked before any write; the application lock quoted by the generated reason is not what serialises this row (lock_domain_parents is also called directly at line 109)'),
    'apps/events/hackathons/admission_lifecycle.py::cancel_registration_locked::save#1': (
        '438cd4c9f48ef2b650747e201ee12d66168c26e71f297f654b3f5867c01fdb65',
        'cohort is the one returned by subject_applications_locked (admission_rsvp.py:13-17, select_for_update on the cohort then its applications); runs inside command()/write_boundary, which row-locks the Event (events/services_write_boundary.py:149) and calls lock_domain_parents (hackathons/admission_transactions.py:172,261-271) so every HackathonTeam and HackathonApplicationCohort of the event is locked before any write; the application lock quoted by the generated reason is not what serialises this row'),
    'apps/events/hackathons/admission_maintenance.py::expire_due::save#1': (
        'efc33a1210470c998d56f3bb2cdce4985da332f9edabf05f8c64a72f6ba92922',
        'cohort comes from subject_applications_locked (admission_rsvp.py:13-17 locks the cohort row then its applications) and maintenance_boundary calls lock_domain_parents (admission_maintenance.py:31)'),
    'apps/events/hackathons/admission_maintenance.py::freeze_closed_applications::save#1': (
        '3efba0e43094c96488b98b7594a11be7d8e81e754b4cea257cf21b8a6321885b',
        'the function takes select_for_update (applications = list(HackathonApplication.objects.select_for_update().filter(event=ctx.even) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/admission_repair.py::repair_host_consent::save#1': (
        'f8d5ff084ff3dc43392f6399437df81972741aa4037d27e31fc0075757117a52',
        'the function takes select_for_update (app = get_object_or_404(HackathonApplication.objects.select_for_update(), event=ctx.event,) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/admission_rsvp.py::extend_rsvp::save#1': (
        '98368caaccbdbba050b092347e48d76cb5d8005c119b175f9ffc818b0b8855ce',
        'item is a child of the cohort locked by subject_applications_locked (admission_rsvp.py:13-17); runs inside command()/write_boundary, which row-locks the Event (events/services_write_boundary.py:149) and calls lock_domain_parents (hackathons/admission_transactions.py:172,261-271) so every HackathonTeam and HackathonApplicationCohort of the event is locked before any write; the application lock quoted by the generated reason is not what serialises this row'),
    'apps/events/hackathons/admission_rsvp.py::rsvp::save#1': (
        '35c48a67a03fa348e07837a8fa40d00d78c67897282372b5eaa9cb102d7a2e1e',
        'cohort is the one locked by subject_applications_locked (admission_rsvp.py:13-17); runs inside command()/write_boundary, which row-locks the Event (events/services_write_boundary.py:149) and calls lock_domain_parents (hackathons/admission_transactions.py:172,261-271) so every HackathonTeam and HackathonApplicationCohort of the event is locked before any write; the application lock quoted by the generated reason is not what serialises this row'),
    'apps/events/hackathons/admission_rsvp.py::rsvp::save#2': (
        '35c48a67a03fa348e07837a8fa40d00d78c67897282372b5eaa9cb102d7a2e1e',
        'the function takes select_for_update (app = HackathonApplication.objects.select_for_update().get(pk=app.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/admission_rsvp.py::rsvp::save#3': (
        '35c48a67a03fa348e07837a8fa40d00d78c67897282372b5eaa9cb102d7a2e1e',
        'item is a child of the cohort locked by subject_applications_locked (admission_rsvp.py:13-17); runs inside command()/write_boundary, which row-locks the Event (events/services_write_boundary.py:149) and calls lock_domain_parents (hackathons/admission_transactions.py:172,261-271) so every HackathonTeam and HackathonApplicationCohort of the event is locked before any write; the application lock quoted by the generated reason is not what serialises this row'),
    'apps/events/hackathons/admission_rsvp.py::rsvp::save#4': (
        '35c48a67a03fa348e07837a8fa40d00d78c67897282372b5eaa9cb102d7a2e1e',
        'cohort is the one locked by subject_applications_locked (admission_rsvp.py:13-17); runs inside command()/write_boundary, which row-locks the Event (events/services_write_boundary.py:149) and calls lock_domain_parents (hackathons/admission_transactions.py:172,261-271) so every HackathonTeam and HackathonApplicationCohort of the event is locked before any write; the application lock quoted by the generated reason is not what serialises this row'),
    'apps/events/hackathons/admission_rsvp.py::withdraw::save#1': (
        '956fbd77c8c56b88d823306aafde728dc6e52f59e0da02804cf44de48b5ddf99',
        'cohort is the one locked by subject_applications_locked (admission_rsvp.py:13-17); runs inside command()/write_boundary, which row-locks the Event (events/services_write_boundary.py:149) and calls lock_domain_parents (hackathons/admission_transactions.py:172,261-271) so every HackathonTeam and HackathonApplicationCohort of the event is locked before any write; the application lock quoted by the generated reason is not what serialises this row'),
    'apps/events/hackathons/admission_stage_assign.py::apply::save#1': (
        '15ce02ff2be76253a09339510ea14fa153c6d5d41e3259ff31bd6cf27fff81e4',
        'the function takes select_for_update (stage = get_object_or_404(AdmissionStage.objects.select_for_update(), pk=stage_id, event=c) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/admission_stage_flow.py::release_stage_locked::save#1': (
        '4491d39c354ce4fb2cd7f99a56fe592028d883b9558bcdd3737c5b29c4163f49',
        'the function takes select_for_update (application = HackathonApplication.objects.select_for_update().get(pk=decision.application) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/admission_stage_flow.py::release_stage_locked::save#2': (
        '4491d39c354ce4fb2cd7f99a56fe592028d883b9558bcdd3737c5b29c4163f49',
        'decision row is a child of the application locked select_for_update at admission_stage_flow.py:76; runs inside command()/write_boundary, which row-locks the Event (events/services_write_boundary.py:149) and calls lock_domain_parents (hackathons/admission_transactions.py:172,261-271) so every HackathonTeam and HackathonApplicationCohort of the event is locked before any write; the application lock quoted by the generated reason is not what serialises this row'),
    'apps/events/hackathons/admission_stage_review.py::submit::save#1': (
        '75f8ea1f7f80f4dc37540b70e9b8548ecc02588402a4279f03bdb4196a9129cc',
        'the function takes select_for_update (stage = AdmissionStage.objects.select_for_update().select_related("event__makerspace").get) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/admission_stages.py::set_panel::create#1': (
        '3f42c55e87baca9f77d8afe85a4d9b76a80721f8b9cae3fac7aa5820fd81d1a9',
        'the function takes select_for_update (stage = get_object_or_404(AdmissionStage.objects.select_for_update(), pk=stage_id, event=c) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/admission_stages.py::set_panel::save#1': (
        '3f42c55e87baca9f77d8afe85a4d9b76a80721f8b9cae3fac7aa5820fd81d1a9',
        'the function takes select_for_update (stage = get_object_or_404(AdmissionStage.objects.select_for_update(), pk=stage_id, event=c) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/admission_stages.py::update::save#1': (
        '381ac4ad18c0e83d17151a85a800b5e362da482b227d553e3eacce65b717cdd8',
        'the function takes select_for_update (stage = get_object_or_404(AdmissionStage.objects.select_for_update(), pk=stage_id, event=c) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/admission_transactions.py::command::create#1': (
        'ccd80a8c2079933f2d52a7e3c05754d141972541351cc90768334f185fee812a',
        'the function takes select_for_update (config = HackathonConfig.objects.select_for_update().get(pk=config.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    # 1290 sweep (decision 1471, c1641419e): a reviews.submit command builds its receipt unsaved and writes it once in finish().
    'apps/events/hackathons/admission_transactions.py::CommandContext.finish::save#1': (
        'de92d6a08e350e90b08e52bb8048778a1056da970ec71dee18c77c8586dbf7e1',
        'finish() runs only inside command(), after write_boundary has row-locked the Event (events/services_write_boundary.py:149) and config = HackathonConfig.objects.select_for_update().get(pk=config.pk) is held; the receipt is unique per (event, actor, operation_uuid) (event_command_operation_unique), so a concurrent replay of the same operation serialises on those locks and on that constraint'),
    'apps/events/hackathons/admission_workflow.py::save_application::save#1': (
        'ce57d391d420e8998ed8a039ad18549a52bb341634694ea8c1c18f00ac0eefd4',
        'the function takes select_for_update (application = HackathonApplication.objects.select_for_update().filter(event=ctx.event, mem) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/admission_workflow.py::save_application::save#2': (
        'ce57d391d420e8998ed8a039ad18549a52bb341634694ea8c1c18f00ac0eefd4',
        'the function takes select_for_update (application = HackathonApplication.objects.select_for_update().filter(event=ctx.event, mem) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/review_workflow.py::assign_locked::create#1': (
        'b76085003a03b705d049b3414c355bea4f0d9b5ffa9f503c64396f56f2a07358',
        'call-chain proof: every caller path ends inside a lock-taking context (events/hackathons/review_workflow.py:assign [with command] | events/hackathons/review_workflow.py:submit [with command]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/hackathons/review_workflow.py::submit::create#1': (
        'd3cb3acf43a9851eb8e1d3e284365d71de193f26206648f5ee0725440a991ff7',
        'the function takes select_for_update (assignment = get_object_or_404(ApplicationReviewAssignment.objects.select_for_update(), pk) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/review_workflow.py::submit::get_or_create#1': (
        'd3cb3acf43a9851eb8e1d3e284365d71de193f26206648f5ee0725440a991ff7',
        'the function takes select_for_update (assignment = get_object_or_404(ApplicationReviewAssignment.objects.select_for_update(), pk) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/review_workflow.py::submit::save#1': (
        'd3cb3acf43a9851eb8e1d3e284365d71de193f26206648f5ee0725440a991ff7',
        'the function takes select_for_update (assignment = get_object_or_404(ApplicationReviewAssignment.objects.select_for_update(), pk) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_coordination.py::finder_profile::save#1': (
        '3d9d1f9d9c7f3e4cc49e3d232efde6325418194af5dbd8dd08103fd3aaafdb60',
        'the function takes select_for_update (row = HackathonFinderProfile.objects.select_for_update().filter(event=ctx.event, member=ac) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_invitations.py::decline::save#1': (
        '0d4b938fb2c7a53ff860a64d3be13444e138f674b43d55eb5012d9b310570ee8',
        'the function takes select_for_update (team = get_object_or_404(HackathonTeam.objects.select_for_update(), event=ctx.event, pk=te) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_invitations.py::decline::save#2': (
        '0d4b938fb2c7a53ff860a64d3be13444e138f674b43d55eb5012d9b310570ee8',
        'the function takes select_for_update (team = get_object_or_404(HackathonTeam.objects.select_for_update(), event=ctx.event, pk=te) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_invitations.py::invite::save#1': (
        '6ba873f4c4cac3f8f60b364ae8bc1a177ae0962381c80967200a5c8acc1a2376',
        'the function takes select_for_update (team = get_object_or_404(HackathonTeam.objects.select_for_update(), event=ctx.event, pk=te) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_invitations.py::invite::save#2': (
        '6ba873f4c4cac3f8f60b364ae8bc1a177ae0962381c80967200a5c8acc1a2376',
        'the function takes select_for_update (team = get_object_or_404(HackathonTeam.objects.select_for_update(), event=ctx.event, pk=te) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_invitations.py::join_request::create#1': (
        '0fa885029bc61516ba5da5ef86769efbc2ce34dc7ba4f2ff9172452191fc644d',
        'the function takes select_for_update (team = get_object_or_404(HackathonTeam.objects.select_for_update(), event=ctx.event, pk=te) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_invitations.py::join_request::save#1': (
        '0fa885029bc61516ba5da5ef86769efbc2ce34dc7ba4f2ff9172452191fc644d',
        'the function takes select_for_update (team = get_object_or_404(HackathonTeam.objects.select_for_update(), event=ctx.event, pk=te) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_lifecycle.py::eligibility_changed_locked::save#1': (
        'babc0eb516486b618c41c3fba7df71969c82c18a512a42119ea76f3648b60101',
        'finder profile row, runs inside command()/write_boundary, which row-locks the Event (events/services_write_boundary.py:149) and calls lock_domain_parents (hackathons/admission_transactions.py:172,261-271) so every HackathonTeam and HackathonApplicationCohort of the event is locked before any write; the application lock quoted by the generated reason is not what serialises this row'),
    'apps/events/hackathons/team_lifecycle.py::eligibility_changed_locked::save#2': (
        'babc0eb516486b618c41c3fba7df71969c82c18a512a42119ea76f3648b60101',
        'the function takes select_for_update (team = HackathonTeam.objects.select_for_update().get(pk=membership.team_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
}

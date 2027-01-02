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
        '98d95f918a0e19d98527bbc5f1c57628d60ebd95eaff7e91dffb744e5b1d54dd',
        'the function takes select_for_update (certificates = list(EventAttendanceCertificate.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/certificates/publication.py::set_policy::save#1': (
        '98d95f918a0e19d98527bbc5f1c57628d60ebd95eaff7e91dffb744e5b1d54dd',
        'event_command (publication.py:27) row-locks the Event; the only other writer of EventCertificatePublicationPolicy (signatory_commands.set_approval_required) also takes _locked(event) plus select_for_update on the policy row (signatory_commands.py:94-97), so both serialise on the Event'),
    'apps/events/certificates/publication.py::set_policy::update#1': (
        '98d95f918a0e19d98527bbc5f1c57628d60ebd95eaff7e91dffb744e5b1d54dd',
        'the function takes select_for_update (certificates = list(EventAttendanceCertificate.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/certificates/seed_installation.py::install_to_event::create#1': (
        '00e3e4f370e8bd7503974e2a3d6f6e7bd7b04a0f89b57a81dcd32da12e222a00',
        'created inside the first event_command block (seed_installation.py:64-75), which row-locks the Event before the body; the quoted select_for_update at line 80 belongs to a later block that promotes the artwork'),
    'apps/events/certificates/seed_installation.py::install_to_event::create#2': (
        '00e3e4f370e8bd7503974e2a3d6f6e7bd7b04a0f89b57a81dcd32da12e222a00',
        'created inside the final event_command block (line 92), which row-locks the Event before the body; the quoted artwork lock is from an earlier block'),
    'apps/events/certificates/seed_installation.py::install_to_event::create#3': (
        '00e3e4f370e8bd7503974e2a3d6f6e7bd7b04a0f89b57a81dcd32da12e222a00',
        'created inside the final event_command block (line 92), which row-locks the Event before the body; the quoted artwork lock is from an earlier block'),
    'apps/events/certificates/seed_installation.py::install_to_event::create#4': (
        '00e3e4f370e8bd7503974e2a3d6f6e7bd7b04a0f89b57a81dcd32da12e222a00',
        'created inside the final event_command block (line 92), which row-locks the Event before the body; the quoted artwork lock is from an earlier block'),
    'apps/events/certificates/signatory_commands.py::save_signatory::save#1': (
        '3e7f3c0cd1d5779704a77ab09f2453ab1960dabb21b7e17f1213ffbf0035f6b4',
        'the function takes select_for_update (row = EventCertificateSignatory.objects.select_for_update().filter(event=event, slot=slot)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/certificates/signatory_commands.py::set_approval_required::get_or_create#1': (
        'a2f336cc4e3ed66a45b6447838a3d43089781aa0f011686dcca0951619e22782',
        'the function takes select_for_update (policy, created = EventCertificatePublicationPolicy.objects.select_for_update().get_or_cre) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/checkin_lists.py::reorder::save#1': (
        'e4d86ef8100066887baf5349be9592f87a30c0befed5c1bb3967c2e7cd9e3cbd',
        'the function takes select_for_update (rows = {row.pk: row for row in EventCheckInList.objects.select_for_update().filter(event=e) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/checkin_lists.py::scan::create#1': (
        '74ccdcff06eb8bb78da6ddb55559b4b777aa5527407ac204be731ca0d42cdcef',
        'the function takes select_for_update (row = get_object_or_404(EventCheckInList.objects.select_for_update(), pk=list_id, event=ev) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/checkin_lists.py::scan::create#2': (
        '74ccdcff06eb8bb78da6ddb55559b4b777aa5527407ac204be731ca0d42cdcef',
        'the function takes select_for_update (row = get_object_or_404(EventCheckInList.objects.select_for_update(), pk=list_id, event=ev) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/checkin_lists.py::update::save#1': (
        '1c0098d172c609749f50222b3e4172642c36a4cf931d687ab16be2f22c635b9c',
        'the function takes select_for_update (row = get_object_or_404(EventCheckInList.objects.select_for_update(), pk=list_id, event=ev) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/checkin_lists.py::update::save#2': (
        '1c0098d172c609749f50222b3e4172642c36a4cf931d687ab16be2f22c635b9c',
        'the function takes select_for_update (row = get_object_or_404(EventCheckInList.objects.select_for_update(), pk=list_id, event=ev) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/contracts/clone_registration.py::copy_programme_locked::create#1': (
        'dd6faa5bf94da132fc5ec5237dac78de53910a1ae84c266f42009fffcc7359c1',
        'call-chain proof: every caller path ends inside a lock-taking context (_duplicate_fenced <- events/services_clone.py:_duplicate_event [with fences]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/contributions/crew_workflow.py::decide::save#1': (
        '1a5db0fd2352cc294056e38eb09c752a3deb0e6680bf15ff3113cf78a6e0c0c0',
        'the function takes select_for_update (crew = get_object_or_404(EventCrewMember.objects.select_for_update(), pk=crew_id, event=ev) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/contributions/crew_workflow.py::end::save#1': (
        'bf16aa4c2b673f5422b42310edcbbc619f1f9298e60f33e95b49793c07a9d020',
        'the function takes select_for_update (crew = get_object_or_404(EventCrewMember.objects.select_for_update(), pk=crew_id, event=ev) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/contributions/crew_workflow.py::reorder::save#1': (
        '726d85489028a0133cb3fe7b1e40ed869029890aa69458b8970250be8c1c7a56',
        'the function takes select_for_update (rows = {row.pk: row for row in EventCrewMember.objects.select_for_update().filter(event=ev) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/contributions/crew_workflow.py::update::save#1': (
        'a69d3f296002909f9ed799e9648fff1ef6ace6f6aa3ca772c006fa96fa4af06a',
        'the function takes select_for_update (crew = get_object_or_404(EventCrewMember.objects.select_for_update(), pk=crew_id, event=ev) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/contributions/grant_sources.py::manual_changed::create#1': (
        '29711dcf12b06ae6d9a0a51cc89a08863411926465c2b1bd8a3cf9552b496493',
        'call-chain proof: every caller path ends inside a lock-taking context (_clear_manual_permissions <- events/services_staff_grants.py:update_permissions [with write_boundary] | events/services_staff_grants.py:revoke_grant [with write_boundary]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/contributions/management_workflow.py::save_posting.mutate::save#1': (
        '9980b9d7430b38bc97be381f9ebab05c1cf163ac7c62c02faa5a1cb13348ae9a',
        'the function takes select_for_update (row = get_object_or_404(EventRolePosting.objects.select_for_update(), pk=posting_id, event) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/contributions/management_workflow.py::save_role.mutate::save#1': (
        '2f8266126fb27f3db325ee5f54c0aca6177c94ee436112c2ff72d7108da4cf5f',
        'the function takes select_for_update (row = get_object_or_404(EventRoleAssignment.objects.select_for_update(), pk=assignment_id,) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/contributions/management_workflow.py::save_shift.mutate::save#1': (
        '2b1d933b0c19ee34a9bfca49802dde0699b4f41f995d0d0846f4424b9cb0f1c5',
        'the function takes select_for_update (row = get_object_or_404(EventShift.objects.select_for_update(), pk=shift_id, event=event) ) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/contributions/notifications.py::deliver_one::save#1': (
        '155b1c27a47fb816ccaa42f3e5de7ba57a5c9998a0a4c911152ecfbec66ae780',
        'the function takes select_for_update (event = Event.objects.select_for_update().get(pk=seed.event_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/contributions/role_workflow.py::apply.mutate::save#1': (
        '6181cbedb613028aedb93fc73c8039682995f618d328d1ffb56db51f30fe5d9d',
        'the function takes select_for_update (locked = EventRolePosting.objects.select_for_update().get(pk=posting_id, event=event)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/credentials/workflow.py::command::create#1': (
        '6e57d6bedb1d444b0aa7072504456b24b27933fd99e2063751a44346becac1f9',
        'the function takes select_for_update (registration = EventRegistration.objects.select_for_update().get(pk=registration_id, event) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/credentials/workflow.py::revoke_locked::save#1': (
        '1d26cbdbb6b7098f89c6b3fa0d71794682f043e5b20cce47dc2c44afda5c0dee',
        'the function takes select_for_update (rows = EventRegistrationCredential.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/embed_policy.py::save_policy::get_or_create#1': (
        'c5a6ee74276185ff7264f6dd0785e23082ce15c0df70e26e886ef6cf41badc98',
        'the function takes select_for_update (policy, _ = EventEmbedPolicy.objects.select_for_update().get_or_create(makerspace=space)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/equipment_window.py::set_return_hours::save#1': (
        '7393e9dafaa5b3521332b30bae778ab0809d998b43109df249c5e112712d8992',
        'the function takes select_for_update (locked = Event.objects.select_for_update(of=("self",)).get(pk=event.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/feedback_modes.py::submit_member_feedback::create#1': (
        '1686ca336f119b0752b35f16b392e0e2db7b3c59256defb15fd17aab4af5d333',
        'the function takes select_for_update (rows = EventRegistration.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/admission_cohorts.py::invalidate_locked::save#1': (
        'a6c9f7dd97adff7528ec39a506e707cfb7831492af92bc36b83ec6f5bee6cfe0',
        'cohort runs inside command()/write_boundary, which row-locks the Event (events/services_write_boundary.py:149) and calls lock_domain_parents (hackathons/admission_transactions.py:172,261-271) so every HackathonTeam and HackathonApplicationCohort of the event is locked before any write; the application lock quoted by the generated reason is not what serialises this row'),
    'apps/events/hackathons/admission_cohorts.py::invalidate_locked::save#2': (
        'a6c9f7dd97adff7528ec39a506e707cfb7831492af92bc36b83ec6f5bee6cfe0',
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
        '594116b10d428cbd544486098b3ab9f433c86ca2bb9c0b925cdfd9f2f2feb3eb',
        'the function takes select_for_update (for app in HackathonApplication.objects.select_for_update().filter(event=event,) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/admission_lifecycle.py::cancel_event_locked::save#2': (
        '594116b10d428cbd544486098b3ab9f433c86ca2bb9c0b925cdfd9f2f2feb3eb',
        'cohort runs inside command()/write_boundary, which row-locks the Event (events/services_write_boundary.py:149) and calls lock_domain_parents (hackathons/admission_transactions.py:172,261-271) so every HackathonTeam and HackathonApplicationCohort of the event is locked before any write; the application lock quoted by the generated reason is not what serialises this row (lock_domain_parents is also called directly at line 109)'),
    'apps/events/hackathons/admission_lifecycle.py::cancel_registration_locked::save#1': (
        '09a183c2bb519a5133497dd09eff9ff1005cee3fae70ba2fb8b8943c9f1f5beb',
        'cohort is the one returned by subject_applications_locked (admission_rsvp.py:13-17, select_for_update on the cohort then its applications); runs inside command()/write_boundary, which row-locks the Event (events/services_write_boundary.py:149) and calls lock_domain_parents (hackathons/admission_transactions.py:172,261-271) so every HackathonTeam and HackathonApplicationCohort of the event is locked before any write; the application lock quoted by the generated reason is not what serialises this row'),
    'apps/events/hackathons/admission_maintenance.py::expire_due::save#1': (
        'dc27c8e484a130b56b3d8071a1468890735cfa625db74449c99c12d23b3fe29f',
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
        'b7b0bf5cffc2482d37bd4193452fd4dc07e4a32f367215a2f4db5f07cb9ac3bf',
        'cohort is the one locked by subject_applications_locked (admission_rsvp.py:13-17); runs inside command()/write_boundary, which row-locks the Event (events/services_write_boundary.py:149) and calls lock_domain_parents (hackathons/admission_transactions.py:172,261-271) so every HackathonTeam and HackathonApplicationCohort of the event is locked before any write; the application lock quoted by the generated reason is not what serialises this row'),
    'apps/events/hackathons/admission_rsvp.py::rsvp::save#2': (
        'b7b0bf5cffc2482d37bd4193452fd4dc07e4a32f367215a2f4db5f07cb9ac3bf',
        'the function takes select_for_update (app = HackathonApplication.objects.select_for_update().get(pk=app.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/admission_rsvp.py::rsvp::save#3': (
        'b7b0bf5cffc2482d37bd4193452fd4dc07e4a32f367215a2f4db5f07cb9ac3bf',
        'item is a child of the cohort locked by subject_applications_locked (admission_rsvp.py:13-17); runs inside command()/write_boundary, which row-locks the Event (events/services_write_boundary.py:149) and calls lock_domain_parents (hackathons/admission_transactions.py:172,261-271) so every HackathonTeam and HackathonApplicationCohort of the event is locked before any write; the application lock quoted by the generated reason is not what serialises this row'),
    'apps/events/hackathons/admission_rsvp.py::rsvp::save#4': (
        'b7b0bf5cffc2482d37bd4193452fd4dc07e4a32f367215a2f4db5f07cb9ac3bf',
        'cohort is the one locked by subject_applications_locked (admission_rsvp.py:13-17); runs inside command()/write_boundary, which row-locks the Event (events/services_write_boundary.py:149) and calls lock_domain_parents (hackathons/admission_transactions.py:172,261-271) so every HackathonTeam and HackathonApplicationCohort of the event is locked before any write; the application lock quoted by the generated reason is not what serialises this row'),
    'apps/events/hackathons/admission_rsvp.py::withdraw::save#1': (
        '721211494e95265cce549e0c55ecc6905d3085104881c24c6a7a0870cb1ebde2',
        'cohort is the one locked by subject_applications_locked (admission_rsvp.py:13-17); runs inside command()/write_boundary, which row-locks the Event (events/services_write_boundary.py:149) and calls lock_domain_parents (hackathons/admission_transactions.py:172,261-271) so every HackathonTeam and HackathonApplicationCohort of the event is locked before any write; the application lock quoted by the generated reason is not what serialises this row'),
    'apps/events/hackathons/admission_stage_assign.py::apply::save#1': (
        '4d911d7fd9dbb81b9de960b2280753ccf33bfd67a3775ae076cef4fb90bb197b',
        'the function takes select_for_update (stage = get_object_or_404(AdmissionStage.objects.select_for_update(), pk=stage_id, event=c) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/admission_stage_flow.py::release_stage_locked::save#1': (
        '4491d39c354ce4fb2cd7f99a56fe592028d883b9558bcdd3737c5b29c4163f49',
        'the function takes select_for_update (application = HackathonApplication.objects.select_for_update().get(pk=decision.application) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/admission_stage_flow.py::release_stage_locked::save#2': (
        '4491d39c354ce4fb2cd7f99a56fe592028d883b9558bcdd3737c5b29c4163f49',
        'decision row is a child of the application locked select_for_update at admission_stage_flow.py:76; runs inside command()/write_boundary, which row-locks the Event (events/services_write_boundary.py:149) and calls lock_domain_parents (hackathons/admission_transactions.py:172,261-271) so every HackathonTeam and HackathonApplicationCohort of the event is locked before any write; the application lock quoted by the generated reason is not what serialises this row'),
    'apps/events/hackathons/admission_stage_review.py::submit::save#1': (
        'b9f33e770c8731533fe0a4675298a8056ac48c30a47734e62f924d7d879d2136',
        'the function takes select_for_update (stage = AdmissionStage.objects.select_for_update().select_related("event__makerspace").get) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/admission_stages.py::set_panel::create#1': (
        'c2a9c824559cedf576ff9da2ad314f8afc3d8215e30e91423a590c535923d9fa',
        'the function takes select_for_update (stage = get_object_or_404(AdmissionStage.objects.select_for_update(), pk=stage_id, event=c) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/admission_stages.py::set_panel::save#1': (
        'c2a9c824559cedf576ff9da2ad314f8afc3d8215e30e91423a590c535923d9fa',
        'the function takes select_for_update (stage = get_object_or_404(AdmissionStage.objects.select_for_update(), pk=stage_id, event=c) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/admission_stages.py::update::save#1': (
        '381ac4ad18c0e83d17151a85a800b5e362da482b227d553e3eacce65b717cdd8',
        'the function takes select_for_update (stage = get_object_or_404(AdmissionStage.objects.select_for_update(), pk=stage_id, event=c) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/admission_transactions.py::command::create#1': (
        '1d1165157a6dd622389b9f5365554b561447419860bf938be419b8e84447b107',
        'the function takes select_for_update (config = HackathonConfig.objects.select_for_update().get(pk=config.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    # 1290 sweep (decision 1471, c1641419e): a reviews.submit command builds its receipt unsaved and writes it once in finish().
    'apps/events/hackathons/admission_transactions.py::CommandContext.finish::save#1': (
        'de92d6a08e350e90b08e52bb8048778a1056da970ec71dee18c77c8586dbf7e1',
        'finish() runs only inside command(), after write_boundary has row-locked the Event (events/services_write_boundary.py:149) and config = HackathonConfig.objects.select_for_update().get(pk=config.pk) is held; the receipt is unique per (event, actor, operation_uuid) (event_command_operation_unique), so a concurrent replay of the same operation serialises on those locks and on that constraint'),
    'apps/events/hackathons/admission_workflow.py::save_application::save#1': (
        'b973741f87d1e2ef1ff64f99e8b193b5e1f385eff0d0f50d62bb34177eec066b',
        'the function takes select_for_update (application = HackathonApplication.objects.select_for_update().filter(event=ctx.event, mem) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/admission_workflow.py::save_application::save#2': (
        'b973741f87d1e2ef1ff64f99e8b193b5e1f385eff0d0f50d62bb34177eec066b',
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
        '08eb52695f7e67f6367f799ca0f68e875350b4bf39ad3f19cc1bfc3edafcb520',
        'the function takes select_for_update (team = get_object_or_404(HackathonTeam.objects.select_for_update(), event=ctx.event, pk=te) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_invitations.py::invite::save#2': (
        '08eb52695f7e67f6367f799ca0f68e875350b4bf39ad3f19cc1bfc3edafcb520',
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

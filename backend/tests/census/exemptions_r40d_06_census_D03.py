"""Reviewed D03 reasons for writes new on 31 December (part 6): each names what stops two callers."""

EXEMPTIONS = {
    'apps/tenant_migration/tenant_dump_publication.py::_discard_failed_registration::save#1': (
        'af1b7faff33e1ab549d478b4c979e2a7ce8e9ef242aa753a3f2fe9695f14bb74',
        'The capture is locked; a published one returns before anything is deleted or marked failed.',
    ),
    'apps/maintenance/asset_moves.py::prepare_asset_move::update#1': (
        '7ba39681b5a9df83f8f112eea8975417a99796574b5e187f0f090efd3e3cf21c',
        'The caller holds the asset FOR UPDATE, which issue and work-order creation also lock; schedules are selected FOR UPDATE before being paused.',
    ),
    'apps/maintenance/repairs/channels.py::_mail_finished::update#1': (
        'cba05718d8dda1829420b3371c80c72ff1515f8fdb0b7b5e5be8cbae0d7d0515',
        "One worker per mail log holds the outbox lease and only a final state is copied, in one UPDATE with nothing read first.",
    ),
    'apps/maintenance/repairs/dispatch.py::_plan_rows::get_or_create#1': (
        '996f3f623cad7a38d6c3f9653a4d7836bb744320efd8983f0ec23ef161fea16d',
        'history.lock holds the issue, so the assignment get_or_create and the repeat-send refusal cannot interleave.',
    ),
    'apps/maintenance/repairs/dispatch.py::_plan_rows::save#1': (
        '996f3f623cad7a38d6c3f9653a4d7836bb744320efd8983f0ec23ef161fea16d',
        'The issue was read under history.lock and only a still triaged one moves to assigned.',
    ),
    'apps/maintenance/repairs/dispatch.py::_claim::update#1': (
        '85992d2275c300a3e0381f5f235cb97f97b59f61debdd8d61c796ef7818e7fe2',
        'The issue lock then the dispatch row FOR UPDATE filtered on queued with no provider id, so a send is claimed once.',
    ),
    'apps/maintenance/repairs/dispatch.py::send_rows::update#1': (
        '5c2ee24975269a8e20c1067e98706e80c293d9f48e2bd86fb0742a3323dc1bb1',
        'Sends happen unlocked after _claim; this UPDATE is filtered on status sending, so an answer already recorded by the mail worker is not overwritten.',
    ),
    'apps/maintenance/repairs/dispatch_sweep.py::_record_answer::update#1': (
        'b3bd3f2380ddf9570b0b1c185f976074b621a659febee5ef4185b503c3215e5e',
        'history.lock plus an UPDATE filtered on sending with no provider id, so one answer is recorded once.',
    ),
    'apps/maintenance/repairs/dispatch_sweep.py::_give_up::update#1': (
        '4f99aa8c40950ceeadfe3067ad97e86df081346030d2634e22db9ce2b255f4aa',
        'history.lock then an UPDATE restricted to rows still unsent past the cutoff; only a changed row is audited.',
    ),
    'apps/maintenance/repairs/maintenance_subjects.py::update_schedule::save#1': (
        'f8c17415f180bbe3c5f878eb160b207b063101951386416c4880922c5a2ee791',
        'The schedule is FOR UPDATE under the space lock, which the asset move also takes, so the moved-unit check holds until commit.',
    ),
    'apps/maintenance/repairs/services_contacts.py::update_contact::save#1': (
        'ae4c58436ae4113d3e51d8947e2914bbef82fd46d5dade33827229813826b0d5',
        'The contact is FOR UPDATE under the space lock and compared with the new phone and email on that row.',
    ),
    'apps/maintenance/repairs/services_issues.py::triage::save#1': (
        'e3d935e3e0415a0e7cd4c44b99f5649615124e6801ac372f1baacbff371ad9e5',
        'history.lock holds the issue and _expect requires REPORTED there, so only one triage creates a work order.',
    ),
    'apps/maintenance/repairs/services_issues.py::reject::save#1': (
        '588e6e17735387c68915c53ec98d89b287920520cbbc137aa9eea5717be4886d',
        'Issue locked; the allowed states are checked on it before the order is cancelled and the issue rejected.',
    ),
    'apps/maintenance/repairs/services_issues.py::assign::save#1': (
        '8c44c3c7e9aae5be1ab06365c5596f75fcac3c287961e9d42fd78552499b6cc5',
        'Under history.lock the assignment get_or_create and the TRIAGED to ASSIGNED step cannot run twice.',
    ),
    'apps/maintenance/repairs/services_issues.py::start::save#1': (
        'b9b7bc84a34025ab764e83021860cd79f21130a9cf34b866c35eb9db0721fc3e',
        'Issue locked and required to be TRIAGED or ASSIGNED before the work order and issue start.',
    ),
    'apps/maintenance/repairs/services_issues.py::fix::save#1': (
        '584306fd16d403e391e0b3536c115de4b6143597050e24a6b71bd488adf8b7ed',
        'Issue locked and open-state checked before photos attach and it is marked fixed.',
    ),
    'apps/maintenance/repairs/services_issues.py::close::save#1': (
        '1f0710f88f87b1d0c9a240117256bce15da7ae917cca2cfa38c8ffa4a77353f1',
        'Only a FIXED issue, read under history.lock, can be closed.',
    ),
    'apps/maintenance/repairs/services_work.py::quote::save#1': (
        '2a5f101dd7388a856775d7fb4df834e6cd8acf6af0545f3897a586ff6fea1ed8',
        'Issue locked and still open when the pending quote replaces the previous one.',
    ),
    'apps/maintenance/repairs/services_work.py::decide_quote::save#1': (
        '3f1c15e112f18cc8e939521b50322985a100a5ae672ea00caf81d37bfd3ba748',
        'The PENDING quote state is checked on the locked issue, so one decision wins.',
    ),
    'apps/maintenance/services_documents.py::_attach_log_document::create#1': (
        'e8d820708d58db86f7282be3ed2e9e94612d44f827fd9036b19132f467d60bff',
        'Machine and log are locked and the object key is checked unattached before storage is charged and the document inserted.',
    ),
    'apps/maintenance/work_orders.py::move::save#1': (
        '34cc3873b47a6069bf8b2b6145faa3897de93f881f8e7f9f42f92a0ae0ba7105',
        'The work order is FOR UPDATE under the space lock and the edge from its current status is checked there.',
    ),
    'apps/space_controls/announcements.py::create::create#1': (
        '0f4d941a14c9b06155e402dbf5e0ed80dfc8c6efd39f2d82e3b0391c9953d46f',
        'A keyed announcement locks the acting admin and looks up the key before inserting; without a key it is a plain insert with no prior state.',
    ),
    'apps/space_controls/held_mail.py::cancel_held_mail::update#1': (
        'e0b18379cf1ed6bc5eeecf1ce5a4bcbf392af5a68ad082c784f37b5a539c7e29',
        'The caller holds the space lock; one UPDATE filtered on unsent retryable mail that is not yet settled.',
    ),
    'apps/space_controls/held_mail.py::close_unknown_mail::update#1': (
        'b6005b4d61b76e18816339a3b2e4ab76f8dbdcc67bfe0ee1f9b446994cb60fdc',
        'One UPDATE filtered on SENDING rows older than the task time limit; repeating it matches nothing.',
    ),
    'apps/space_controls/held_notices.py::_envelopes::update#1': (
        'dd973df1aea19b290bada9099be32cb5377fbaf5291ca9ca04c7627802f0577a',
        'Envelopes are locked and waiting deliveries selected FOR UPDATE before those exact ids are skipped.',
    ),
    'apps/space_controls/held_notices.py::_room_messages::update#1': (
        '501fca0c0975635d870bdb8615b265d4a2be563a52798e38ecd2ef56dea51be3',
        'A single UPDATE whose filter is the pending or retryable state itself.',
    ),
    'apps/space_controls/held_notices.py::_browser_wakeups::update#1': (
        '798e33911185372d8393654f3c6e4be59e531aca7457c28d4699472a3cd2c7b9',
        'A single UPDATE setting the sent sequence with F() where a wake-up is still pending.',
    ),
    'apps/space_controls/schedule_mail.py::_send_reminder_locked::save#1': (
        'fdccf903bf54a5dd36f760c657cf4483eb88912308bd410923d26dc7ba3609eb',
        'The schedule state is locked by the caller of this _locked helper; the due reminder keys are computed from it and appended under that lock.',
    ),
    'apps/space_controls/services_schedule.py::schedule_purge_after_archive::save#1': (
        '37db77f10e29304d15e293b95ebb3dcb315c8edbc8a0c6c4223e4d0c68be1791',
        'Callers hold the space and schedule-state rows (_locked_pair, or locked_space and locked_state) when the archive date becomes a purge date.',
    ),
    'apps/boxes/services.py::revoke_qr_code::save#1': (
        'c9ea1ab70a72c18e8342c817db56258d699281e38cdef4a245748d6a915ebf04',
        'A write boundary on the space plus the code FOR UPDATE; revoked status and open loans are checked on that row.',
    ),
    'apps/core/lock_order.py::_acquire_rows::execute#1': (
        '67d0bbdb153e5b0f0caaa8ab441bd9aff76ff3a1c73062838f07ae28847f419a',
        'Not a write: runs the makerspace SELECT with FOR KEY SHARE and rechecks the gate.',
    ),
    'apps/data_export/services.py::_claim_job::save#1': (
        '6ec434134e9a7bf00449efbb51c7a52730de19b64ed42281f7b7c3e48d051c3b',
        'The export job is locked through lock_audited_rows and must still be PENDING and unexpired before it becomes RUNNING.',
    ),
    'apps/encryption/look_alike_rows.py::settle_before_encryption::update#1': (
        '4354f25b4c6a35313b184b0e5b73fbb0f5d6113e83760ad602c6e1dcd6961530',
        'Update-time command before encryption is switched on; each update rewrites one stored look-alike value by primary key, with the app not yet serving.',
    ),
    'apps/encryption/services.py::_publish_rotation::create#1': (
        '050b2b4c4089a67c80d031f5f3ae620153125635d1d5bcd64735e77cc766120a',
        'Space lock and the active key FOR UPDATE; a changed version refuses, so two rotations cannot both publish.',
    ),
    'apps/event_reimbursements/programme_workflow.py::_resume_award_clock::save#1': (
        '4ab265e62fff4b7e4bd6184465441ac7b82afaf146991265a7272cf966bf3838',
        "Under the programme command's event locks, with each award selected FOR UPDATE before its dates are moved.",
    ),
    'apps/event_reimbursements/programme_workflow.py::_resume_claim_clock::save#1': (
        '01d199b34fe143fdb62367c2bd9a440a1093a5da1aed65f9eb28efefa750624a',
        "Both callers hold the events' locks and only call this while clock_paused_at is set; it is cleared before they release.",
    ),
    'apps/groupings/assign.py::set_staff_scope::bulk_create#1': (
        'ed8fb5b03ab7f992ad055d3567a1a8159d536e9e0ecc98bf88a796f1e7ee60b9',
        'locked_space and the staff membership FOR UPDATE; existing values are read under them, so only missing rows are inserted.',
    ),
    'apps/hosting_requests/workflow.py::submit_invited::save#1': (
        'f9aaa8e4b36dbfb28f2a5e279a5c73bc61797947af9590b7b45c9aee4f516622',
        '_live_invitation takes the invitation row with lock=True and refuses one already answered before this transition and save.',
    ),
    'apps/id_programmes/holders.py::redact::save#1': (
        'a73614d95849e9f52ef9a5619604d14e657c393126c5d9389a312062f2aa2abd',
        'Card erasure writes fixed blanks; a second run stores the same values.',
    ),
    'apps/id_programmes/services.py::create::create#1': (
        '2aea4a9daa6e6dc789fad267b0dc9b71027c0d2513e953c8367efbc5ca1da5da',
        'Space and organization rows are locked before the duplicate name check, slug choice and create.',
    ),
    'apps/id_programmes/views.py::ProgrammeDetailView.patch::update#1': (
        '578cf1aff128399036619fbc6308c3f60717cb75b6239a3fe35641e5a5331e7b',
        'Not a database write here: services.update is a function call that locks the programme and compares the version itself.',
    ),
    'apps/managed_hosting/billing.py::create_invoice::create#1': (
        '7ca3a2b7f3ca378e62a5bcaf70dc2a2bbe241f249dadb8016beea284819eec9a',
        'The space row is locked and the operation receipt looked up before an invoice is created.',
    ),
    'apps/managed_hosting/billing.py::_settle::save#1': (
        '2ac0462d7dde1083c783f931dfda344125b7da84b42890cc66b4e6fef00bc7c6',
        'Both callers, record_payment and the gateway settle, lock the invoice and require OPEN first; settle also catches the receipt IntegrityError, and receipt and status commit together.',
    ),
    'apps/managed_hosting/billing.py::void::save#1': (
        '2db0c1140ca6eb61b5299ff50ed08819ee994c626ea678712b1e4c6722a57a94',
        'The invoice is locked and must be OPEN before it is voided.',
    ),
    'apps/member_answers/reminders.py::claim_round::save#1': (
        '511d199f6d8511312677235677a65601fab16a16b15b1bc4d242e047f451d599',
        'The membership row is FOR NO KEY UPDATE before the reminder is read FOR UPDATE, so the round cap and spacing are checked once.',
    ),
    'apps/notifications/tasks.py::_hold_unknown_push::update#1': (
        '6d8c28b6742915cfd01182a5e58ffd0d54c07a010ad2f7a1157795937a546976',
        'The delivery envelopes and parent rows are locked; only those held parents not already successful are marked, by key.',
    ),
    'apps/organizations/admin_organizations.py::OrganizationAdmin.save_model::save#1': (
        'ace278e423d3062b4eed90d438a6e1c2cdcb0fc5e361051637e647a3f81d1c37',
        "The organization row is FOR UPDATE and the form's edit_version compared with it before the changed fields are saved.",
    ),
    'apps/organizations/services_invitations.py::create_invitation::create#1': (
        'a4ccfc297a52f25f8beb9a6ad0787ddc3158a4fe49f5c2c7e2809f22b5ce3e6c',
        'Organization row and governance membership locked; the operation receipt is looked up there before an invitation is created.',
    ),
    'apps/procurement/restock_declines.py::decline::update#1': (
        '1077ec10b9a7f3dd1462618bb7c544b46dfcb1ce14c30cf6dc7860e88894bc57',
        'Callers hold the item; the UPDATE itself requires the stock to still be at or below its reorder point.',
    ),
    'apps/procurement/services.py::move_to_printing::save#1': (
        'e1d25bc2379e9ddff5dcbc2e4364b17a7c4316722328730c7bb37008a05b6ea0',
        'The To-Buy row is FOR UPDATE and checked as not yet moved before the spool or printer is made and recorded on it.',
    ),
    'apps/procurement/services_bought.py::stamp_progress::save#1': (
        'fb954b42d27aa9a2abcbab969de2346a7f9a28877cbcabc1f1ef6205dee25851',
        'Runs on a row just created, or on the item perform_update selected FOR UPDATE, with the previous status read from that row.',
    ),
    'apps/procurement/services_bought.py::mark_bought::save#1': (
        'ba3bc12dab22e2ce36a2fcb556a1bb4a3f3ab30f84b73d0cddd671477efad4ce',
        'The item is FOR UPDATE and must still be open, so one purchase records one expense and one restock.',
    ),
}

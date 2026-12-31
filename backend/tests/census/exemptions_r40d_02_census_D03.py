"""Reviewed D03 reasons for writes new on 31 December (part 2): each names what stops two callers."""

EXEMPTIONS = {
    'apps/accounts/security_not_me.py::use::create#1': (
        '35373adba9751bcda0b0ddde667616626c87b488b453d7a6dc5b8e37d73421b8',
        'The sign-in link is created inside the not-me transaction, after lock_first, the credential revocation, the alert FOR UPDATE and the User row FOR UPDATE; a used alert is refused by the locked read.',
    ),
    'apps/accounts/security_not_me_left.py::_close_row::update#1': (
        'f3b734ed2b0e78ec32766c742ed7214f9e7f7a45e78eb8dc3b4be54ecfb75fd8',
        'A single UPDATE filtered on revoked_at IS NULL under tenant_write; a second run matches nothing.',
    ),
    'apps/accounts/security_not_me_links.py::_revoke::update#1': (
        'f74a971ddf60a191d11aba2846212b4bad80ce85c65b8bdb195a38c53f9c0018',
        'One filtered UPDATE per grant inside its own transaction; the revoked-at-null filter of the queryset makes a repeat match no row.',
    ),
    'apps/accounts/security_not_me_links.py::_cancel_merges::update#1': (
        '039c1bd025ccab8bc1439bb7519510779fd8fe0ca4ef991e84f162c3745ddb0c',
        'A single UPDATE from the open states to CANCELLED; a merge that already finished is outside the filter.',
    ),
    'apps/accounts/security_sign_in_link.py::hold_for_reset::create#1': (
        '0890de2f11cdb890866f4f41ad830f8edb511a005e93b80c00466fc999a2db51',
        'The MFAChallenge row was created by this call with a secret nobody else holds yet; it is read back by that digest.',
    ),
    'apps/accounts/security_sign_in_link.py::hold_for_reset::save#1': (
        '0890de2f11cdb890866f4f41ad830f8edb511a005e93b80c00466fc999a2db51',
        'Marks the challenge just created as a reset link; no other caller can know its digest before this commits.',
    ),
    'apps/accounts/security_sign_in_link.py::completed::save#1': (
        'ad060e053894146d089cf53435d5bf01be1b780564635d585d413bff19b00964',
        'The challenge row is selected FOR UPDATE before the completed mark is merged into its context.',
    ),
    'apps/accounts/security_sign_in_link.py::replace::create#1': (
        '8c8ee126b5c5516d72850a3ed40358dc74b920c78a594211febd30691d2fba98',
        'The caller holds the User row FOR UPDATE and asked renewable under it, so two resends cannot both leave a live link.',
    ),
    'apps/accounts/services_registration_release.py::_release_self_registration::save#1': (
        '17abeef0b3ed466baab646ff1b9194eb3a1864879baae8cffebdcd2624075656',
        "Both callers hold the stale signup's User row FOR UPDATE and test releasability on that row before releasing it.",
    ),
    'apps/accounts/services_staff_invitations.py::_create::create#1': (
        '2c5ced4bfa780e70a3595d914040ff3771d3d5048ae3c416b88bd1c76bcea555',
        'The insert is guarded by the partial unique constraint uniq_open_staff_invite_email; the second open invitation gets a validation error.',
    ),
    'apps/accounts/services_tokens.py::blacklist_live_tokens::bulk_create#1': (
        '105b3b7a704ed95f38377f69a5224f6ae9d4d97593d3c2b1d151483a6cef96f2',
        'bulk_create with ignore_conflicts on the unique blacklisted token, so two revocations blacklist each token once.',
    ),
    'apps/accounts/staff_account_lifecycle.py::restore_standing::save#1': (
        '8f78e676c5fecacb0cb92eb99c2a7d9cc447a197b19f724803f03dc298640022',
        "Both callers (admin action and access view) hold lock_standing's space rows and User lock while the quota is checked and the status written.",
    ),
    'apps/accounts/staff_account_lifecycle.py::enable_account::save#1': (
        'ef27e6c173ea96caf13fdd975a37705eec93d9cb176b1da70a58b37b14ac8dea',
        "lock_standing locks the person's spaces and then the account; disabled and pending-deletion are read under it.",
    ),
    'apps/accounts/views_password.py::_confirm_legacy_link::save#1': (
        'a1a6996bbaf078f85e225688ee69d68cb491efc02d7849cec80c7caea2c1aba4',
        'lock_credentials locks the account and the reset token is verified again on the locked row, so one link sets one password.',
    ),
    'apps/accounts/walk_in_account_link.py::redeem.write::save#1': (
        'fb0d4a4fb317179ce2690d6c92904e169579e03aed31c0d144c5b48454e7af94',
        'The credential writer runs inside transition_walk_in_to_account under its row lock and reads active state and address again before writing.',
    ),
    'apps/apiclients/models_tokens.py::PersonalAccessToken.issue::create#1': (
        '28a0452b3ab9e3baf3e7a960257f1951405375985e445becc9ec6468f6dffc36',
        'The User row is locked first, then live tokens are counted and the new one inserted, so the cap cannot be passed by two requests.',
    ),
    'apps/makerspaces/account_profile_account_merge.py::merge_profiles::update#1': (
        '7b372d699c55ec964257db7381c13a4c70d6f3c75729eca10315143e3d6e44bb',
        'Inside the account merge, which holds both accounts; both profiles are selected FOR UPDATE before projects are moved.',
    ),
    'apps/makerspaces/guest_pass_lifecycle.py::_expire_pass::save#1': (
        'a81f1dc63995647343f57a85fe9d627a07a60b3c8dee7c68c8c9b2e25424582a',
        'The space, then the pass FOR UPDATE; live status is read from the locked row, so one expiry is recorded.',
    ),
    'apps/makerspaces/guest_pass_sponsoring.py::_invite::create#1': (
        '92bd60ab94041c62f9df60f75804a3661e952b946c0e0590de97f42ca0574a76',
        'require_membership_feature_locked takes the space row lock first, so the per-sponsor and daily counts and the insert are serialised.',
    ),
    'apps/makerspaces/guest_pass_staff_invites.py::invite::get_or_create#1': (
        'd773a1dfb9bd44af0d0165d765526186bf07675c8cc3c065900223d66689e817',
        'Space row lock from require_membership_feature_locked, then get_or_create on the open offer for that address and day.',
    ),
    'apps/makerspaces/limits_usage.py::release_storage_locked::update#1': (
        'c228f94d365f3edec620e645bc4e5bcea521006561cca9de42e3aa2989b4b76d',
        'One F() UPDATE with Greatest inside a transaction that already owns the space row, so no stale total is written back.',
    ),
    'apps/makerspaces/management/commands/recompute_storage.py::Command._recompute_locked::update#1': (
        'e60ba1d652b81af8619d93d5dd7fc18e194f80df58ffefef7df3f63dbcf0f33b',
        'The space row is locked first and the counter is written by one UPDATE that also requires the deployment still in normal recovery mode; anything but one row raises.',
    ),
    'apps/makerspaces/management/commands/setup_instance.py::switch_backups_on::update_or_create#1': (
        '48b3c3aa49a4a3bbb759b6a291ace02551aa11b8e19ef144c14574c269cf2b2e',
        'Called only by setup_instance for the superadmin it just created; it writes a fixed True on the single settings row, so a repeat changes nothing.',
    ),
    'apps/makerspaces/member_card_storage.py::_attach_upload::save#1': (
        'e1a489a5335a2573cc52c3bb060724d444680478576d6a4cf4ba1ea23a12f28c',
        'The space lock, then the card FOR UPDATE; active state and the unused object key are checked on that row before the photo columns and quota move.',
    ),
    'apps/makerspaces/membership_erasure.py::erase_space_records::save#1': (
        'c05a3022d78fcf4b469c581940ec0d9433ba234da28c9a0e9a2aa70ff31fdcea',
        'Both callers (member erasure and the account purge) hold the space lock; every imported row gets the same fixed blanks.',
    ),
    'apps/makerspaces/membership_freeze.py::PausesActive.__init__::update#1': (
        'b9fd3ae4df9d14cd7839e4872e385cdfaaeffa2490da79e9c93ecdd9ba4bd295',
        "Not a database write: it adds the count and member list to the exception's response dictionary.",
    ),
    'apps/makerspaces/membership_import_accept.py::finish_import::save#1': (
        '0143d72bc418feca5aa47e760ef67bb7f10929f8710b25d2ef2e2bfb3b415eff',
        'finish_import runs under the space lock of the accepting transaction (invitation accept or legacy add, which also locks the membership); the record is read and written inside it.',
    ),
    'apps/makerspaces/membership_import_accept.py::finish_import::save#2': (
        '0143d72bc418feca5aa47e760ef67bb7f10929f8710b25d2ef2e2bfb3b415eff',
        'The same transaction marks the imported row accepted after the membership is made; the space lock keeps a second acceptance out.',
    ),
    'apps/makerspaces/membership_renewals.py::_expire::save#1': (
        'b0a9efdac2e827a6a13f080eb1e8dde8739753da72175110f9c45f38badb64f7',
        '_process holds the membership and the term FOR UPDATE, and the import path passes a term it just created; a term that is not ACTIVE returns.',
    ),
    'apps/makerspaces/migration_support/duplicate_places.py::cancel_extra_places::execute#2': (
        '0f226cd36fd6654a4a614406cccd70bf36d9def9e94b0bd06ab76f55a56f57b5',
        'One-off migration cursor run while the app is stopped for the update; it cancels only the ids ranked as extra places just above.',
    ),
    'apps/makerspaces/migration_support/duplicate_places.py::cancel_extra_places::execute#3': (
        '0f226cd36fd6654a4a614406cccd70bf36d9def9e94b0bd06ab76f55a56f57b5',
        'Same migration: a single UPDATE that only touches charges still pending for that cancelled place.',
    ),
    'apps/makerspaces/migration_support/duplicate_places.py::open_refund_cases::create#1': (
        '4e4c6d4ae859ae45df31c73f666bcb5d01a7ffb8f76af7d5a182c69e090cd63a',
        'Data migration on a stopped app; the query excludes any charge that already has a refund case, so a re-run opens none.',
    ),
    'apps/makerspaces/migration_support/early_release_access.py::_repair_grant::get_or_create#1': (
        '3dbeca0d55e0cb17d4b568c2553bfcaf22eff6e4fdc447b2da17cecff624a5af',
        'Upgrade repair run from a migration with the app stopped: get_or_create on the live grant of that member and type, never touching one staff changed.',
    ),
    'apps/makerspaces/migration_support/upgrade_preflight.py::held_address_warnings::execute#1': (
        'e84485d7c1121cad0a4fc589761bee908aab54f5f16c9e8e5ea94ecbf39fe648',
        'A SELECT in the update preflight; it reads held addresses and writes nothing.',
    ),
    'apps/makerspaces/migration_support/upgrade_preflight_records.py::duplicate_app_problems::execute#1': (
        'e2a6b0984f86e6b2d4c500f515c843c660313e0e49f63f4267d82461211947b0',
        'A SELECT in the update preflight that lists duplicate app registrations; no write.',
    ),
    'apps/makerspaces/migration_support/upgrade_preflight_records.py::old_archive_notice::execute#1': (
        'd14b16b1038efd304dbd1811dc9584c9220011fc7235a082095c899f62160a68',
        'A SELECT COUNT in the update preflight; no write.',
    ),
    'apps/makerspaces/purge_object_receipts.py::record_purge_object_receipts::bulk_create#1': (
        '7f646d351477c18253fd63a2599038db188137413fd4ecc7fe297dbb2bb5e9b5',
        "_one_purge_at_a_time takes a transaction advisory lock, so two space purges cannot both decide a shared file is somebody else's.",
    ),
    'apps/makerspaces/staff_limit_release.py::StaffLimitsConfirmationRequired.__init__::update#1': (
        'c0f0f0c446f675f0946a6ff5164ddd1ac114f6b650cc15be58d5fa0c464aa318',
        "Not a database write: it adds staff names and counts to the exception's response dictionary.",
    ),
    'apps/makerspaces/staff_limits.py::apply_limits::create#1': (
        '0183d6461aeaec493570d7e8c5d6224c58bb9bee648f49e39f19ce1a89acd26c',
        'The staff membership was created in this same uncommitted transaction, so no other caller can see or scope it yet.',
    ),
    'apps/makerspaces/staff_limits.py::apply_limits::bulk_create#1': (
        '0183d6461aeaec493570d7e8c5d6224c58bb9bee648f49e39f19ce1a89acd26c',
        'Same freshly created membership: its unit and grouping rows are inserted before anyone else can reach it.',
    ),
    'apps/makerspaces/storage_reservation_uploads.py::_claim_upload::save#1': (
        '237b8bc5d5a3d5f0f2a4331705f832bcbbb5df606c79a1f9218692d88d82fd16',
        'The space (nowait), then photo, finalization, retention and reservation rows FOR UPDATE; lease, expiry and consumption are all read from those locked rows before the claim is stamped.',
    ),
    'apps/makerspaces/storage_reservation_uploads.py::_finish_upload::save#1': (
        '9838993decffd18799b88360bad60ccb42e469c173f43db531aea00f8df9e749',
        'The space lock, then claimed_receipt re-reads the reservation and compares the claim version; a changed claim raises instead of releasing.',
    ),
    'apps/makerspaces/subdomain_decisions.py::_decided::save#1': (
        '48f591766cc977f3492e5c825a4e41e21545db462134c848a7c10686d91e2d71',
        'Both callers pass a request read through _pending, which locks the space and then the request FOR UPDATE and refuses one not PENDING.',
    ),
    'apps/makerspaces/volunteer_credit.py::restore_credit_rows::create#1': (
        '43796f05d0fe4973dcc6a05b1fae38adee4f3ba30d552792293df71dcdc3fa2c',
        'Callers pass credit rows they hold FOR UPDATE, and the restored-audit entry for each credit is looked up first, so one credit is replaced once.',
    ),
    'apps/makerspaces/volunteer_credit.py::void_credit::save#1': (
        '7cbea5f14ea0e582369bb6c4c928fbf8493688a44ce69d79f6a9aab52293f1fe',
        'The space lock then the credit FOR UPDATE; only an AVAILABLE credit is voided, so applying and voiding cannot both win.',
    ),
    'apps/makerspaces/volunteer_hours.py::review_entry::save#1': (
        '7532cdec8f0d1febb092a14e9b6fb8f33b776f437dbe0b80a3e4f033ca7e93e9',
        'The space lock then the hour entry FOR UPDATE; a decided entry is refused under that lock.',
    ),
    'apps/events/addons.py::create_addon::create#2': (
        '07972e590bfca19eb6f98c3d15ea210eeeae918c013eb5c1dad4e9c4caf02e5f',
        '_locked takes the space and event rows before the add-on and its variants are inserted; duplicate labels are refused from the payload first.',
    ),
    'apps/events/collaborator_services.py::invite_collaborators::create#1': (
        'bf93208c273082f57aa2570877f871a98080e64afded3eb851aaa44595035908',
        'All involved spaces are locked in order, then the event; the collaborator set is compared again under those locks before a missing row is inserted.',
    ),
    'apps/events/contributions/grant_sources.py::speaker_granted::create#1': (
        '924fd84fd16d512d22f1da52c7dddc0b2c5c98ad1117b3e18adf11603159ee1d',
        'The caller holds the event row lock, so the live-speaker-entitlement check and the insert cannot run twice.',
    ),
    'apps/events/hackathons/admission_maintenance.py::_return_frozen_time::save#1': (
        '57b973ec91d22b758e2fab51ff576d4ba668f6931e903fb67a5f43b90e7662fe',
        'maintenance_boundary locks the event and each application is taken FOR UPDATE; the audit entry for this move is checked there, so the time is returned once.',
    ),
    'apps/events/hackathons/admission_maintenance.py::renew_missed_offers::save#1': (
        '76a78e72aabaea920f1cbd13af797741495eb9764cb100174980fde8e56dcd3e',
        "Under maintenance_boundary's event lock with each application FOR UPDATE; offered state and the earlier renewal are read on the locked rows.",
    ),
    'apps/events/hackathons/admission_maintenance.py::promote_waiters::create#1': (
        '57ababec634efd44780687b0e9ade48f95acf226261648b6729e8611967382cc',
        'The hackathon command locks the event, checks the expected config version and replays by receipt before the batch is inserted.',
    ),
}

"""D03 per-site review, lane A (apps a-l), decision 827: exact key -> (AST fingerprint, site-specific reason)."""
EXEMPTIONS = {
    'apps/accounts/account_deletion_credentials.py::revoke::save#1': (
        'f8b10ecc4d5b0b3020fa1f9a89a8469bd28c3fcde3ccc8cec96c84271c670005',
        'credential_generation bump and envelope/token writes run on the user row that the caller account_deletion (atomic block, line 119) loaded with select_for_update(no_key=True); concurrent runs serialise on that row lock'),
    'apps/accounts/account_deletion_credentials.py::revoke::update#1': (
        'f8b10ecc4d5b0b3020fa1f9a89a8469bd28c3fcde3ccc8cec96c84271c670005',
        'credential_generation bump and envelope/token writes run on the user row that the caller account_deletion (atomic block, line 119) loaded with select_for_update(no_key=True); concurrent runs serialise on that row lock'),
    'apps/accounts/account_merge.py::_merge::save#1': (
        '92ecb64216971cc6d759b9550169a995100b2f4ce04021fd34263eb2e41636eb',
        'intent saved is the AccountMergeIntent returned by locked_intent (select_for_update) inside @transaction.atomic, and both User rows are re-fetched select_for_update before any write; merge runs once per locked intent'),
    'apps/accounts/account_merge.py::_walk::update#1': (
        '8c622e8a07922e9885558f375c249c8cc728cbd908ca126ce1f0f575e2966241',
        're-pointing updates set the column to the constant survivor_id (idempotent, no read-derived value) under _merge, which holds select_for_update on survivor and source users plus the makerspaces'),
    'apps/accounts/account_merge.py::_walk::update#2': (
        '8c622e8a07922e9885558f375c249c8cc728cbd908ca126ce1f0f575e2966241',
        're-pointing updates set the column to the constant survivor_id (idempotent, no read-derived value) under _merge, which holds select_for_update on survivor and source users plus the makerspaces'),
    'apps/accounts/account_merge_proofs.py::_close::save#1': (
        'def252dc08f866996b9f0ddb48f69f121e5b685aad3f4315c7120a1b41118740',
        'only called with an intent obtained from locked_intent/select_for_update (start, prove, count_failure paths); writes constant state/digest values'),
    'apps/accounts/account_merge_proofs.py::count_failure::save#1': (
        'd3b05ccf98fbc05d267afe20126b924f93c9a8d67c57834fc93fe70e1ceb4dbe',
        'attempts += 1 on the intent that prove() fetched via locked_intent (select_for_update) in its atomic block; the passkey caller also passes a locked intent'),
    'apps/accounts/account_merge_proofs.py::prove::save#1': (
        'ce6bcef425776ef265f6c7144546685dae4b89241766b31f7d937db4a6fd4cd3',
        'intent comes from locked_intent (select_for_update, line 87) inside transaction.atomic, so state/proved_at writes serialise per intent row'),
    'apps/accounts/account_merge_proofs.py::resend::save#1': (
        '576c8e613d0ba61e2d13db07231a841ccc39288985e7aa59730f0503a862b3cb',
        'intent from locked_intent (select_for_update) in atomic block; resends += 1 is derived from the locked row, so two resends cannot both read the same count'),
    'apps/accounts/account_merge_proofs.py::start::create#1': (
        'a182b0b3ba578db9b655898995a4511525a80b285be78d50161296418195b85b',
        'insert of a brand-new AccountMergeIntent row not visible to others; open intents of the survivor are cancelled under select_for_update first, and a duplicate open intent would only be an extra independent proof attempt (each merge targets one locked intent id)'),
    'apps/accounts/account_merge_shell.py::shell::update#1': (
        '9b4ede6b5ed572d45a339ef46e4e2c46c3fb662c5faf006936f1750095a6cd49',
        'updates the source User shell loaded under select_for_update in _merge; credential_generation+1 derives from that locked row, run once per merge'),
    'apps/accounts/account_merge_shell.py::shell::update#2': (
        '9b4ede6b5ed572d45a339ef46e4e2c46c3fb662c5faf006936f1750095a6cd49',
        'updates the source User shell loaded under select_for_update in _merge; credential_generation+1 derives from that locked row, run once per merge'),
    'apps/accounts/account_merge_walk.py::revoke_loser::update#1': (
        '8196eb918338cb01e96f2cde457f68605c299dd8360e6692174f448ad35a795d',
        'sets constants (revoked/inactive flags) on a single pk, idempotent; only called from _walk inside _merge which locks both users'),
    'apps/accounts/account_purge.py::_finish_global::update#1': (
        '44be3a9b1c6a6b1fa788d345dd1c6e64091cbd66fa0b058f8a75c5bf8b24e04c',
        'user re-fetched select_for_update(no_key=True) inside transaction.atomic and _ready re-checked under the lock before the save'),
    'apps/accounts/account_purge_aliases.py::scrub_merge_records::update#1': (
        '0bcf6f9bcbab358f7eac4d1917e26b38f24405ebba48c4b022b28b0506568a35',
        'sets snapshot_scheme/ciphertext to constants (SCRUBBED, empty) on rows by pk; idempotent and called only from the purge flow that holds the user row lock'),
    'apps/accounts/account_purge_scrub.py::_scrub::save#1': (
        '59158838fb4c8e5199db42faaf02715b0b7f0b6a8265e47fa91673e6a397321d',
        "save(update_fields) of constant scrub values (or values derived from the row's immutable pk); idempotent so interleaving purge passes write the same result"),
    'apps/accounts/account_restore.py::restore_locked::save#1': (
        '81af0c658cfd0605121961e907eca4aa74bb9b971b5369f0b91b0a750382ac18',
        'docstring contract and all three callers (email, phone, social) pass a User fetched select_for_update(no_key=True) via locked_proof/atomic; credential_generation += 1 derives from that locked row'),
    'apps/accounts/account_restore_email.py::confirm_email::save#1': (
        '8c77c69cc00b9331fe3ffd654b2012913d2757778f601c7aa66cdd9dcded9cdc',
        'both row (PasswordResetEnvelope) and user come from recovery_locks.locked_proof, which re-fetches the envelope with select_for_update and the user with select_for_update(no_key=True) inside the atomic block'),
    'apps/accounts/account_restore_email.py::confirm_email::save#2': (
        '8c77c69cc00b9331fe3ffd654b2012913d2757778f601c7aa66cdd9dcded9cdc',
        'both row (PasswordResetEnvelope) and user come from recovery_locks.locked_proof, which re-fetches the envelope with select_for_update and the user with select_for_update(no_key=True) inside the atomic block'),
    'apps/accounts/account_restore_social.py::start_social::create#1': (
        '41e2843ece8ea0c9b0f2e52b9ac89a9922d568a669ddc2ffe452e9f0f3d19e39',
        'insert of a brand-new AccountRestoreIntent keyed by a fresh random token_digest (secrets.token_urlsafe); the row is invisible to any other writer until committed'),
    'apps/accounts/admin.py::UserAdmin.restrict_access::save#1': (
        '44438c4593939ba75d56896d78399f996b735088bbf004d8c3791a7ec7c1a618',
        'writes constants chosen in the admin form (access_status, restriction_reason) with update_fields; no value derived from an earlier read, so interleaved admins just leave the last chosen constants'),
    'apps/accounts/channel_usage.py::_upsert::update#1': (
        '4e88896e044db3280aa1cde2d26dbaeee765cdd85b2dc4472fed940798479e26',
        'increments via atomic F("count") + n; the missing-row case relies on the ChannelUsageDay unique key (channel, area, makerspace, day) with an IntegrityError fallback to the same F() update'),
    'apps/accounts/channel_usage.py::_upsert::update#2': (
        '4e88896e044db3280aa1cde2d26dbaeee765cdd85b2dc4472fed940798479e26',
        'increments via atomic F("count") + n; the missing-row case relies on the ChannelUsageDay unique key (channel, area, makerspace, day) with an IntegrityError fallback to the same F() update'),
    'apps/accounts/channel_usage.py::flush_usage::execute#1': (
        'e8ddfe6b42fdad4e18dc884a81cf1c03cc5e7bba505a37c6e5d97abed159edc4',
        'not a SQL write: execute() is the Redis pipeline existence check; each hour bucket is claimed by an atomic Redis RENAME so only one worker drains it (the loser catches the error and continues)'),
    'apps/accounts/channel_usage.py::record_call::execute#1': (
        '3dd000ad9c74c47c3a3c3396f9ec0cc725ee721b911df7259dedc9f2b8996385',
        'not a SQL write: execute() flushes a Redis pipeline whose only mutation is the atomic HINCRBY counter plus EXPIRE; no read-derived value'),
    'apps/accounts/credential_revocation_helpers.py::revoke_authentication::get_or_create#1': (
        '5fddfc06964b22a0850e70b121cdc6725e41cf00da499610d59b73c27c301184',
        'BlacklistedToken.get_or_create(token) is serialised by the one-to-one unique constraint on token; remaining writes are idempotent deactivations to constants'),
    'apps/accounts/credential_revocation_helpers.py::revoke_pending_proofs::update#1': (
        '8389a4339266097432f009c61b576578fd5353f9709a226c9aed1d3ca57b7082',
        'conditional bulk UPDATEs (consumed_at IS NULL filter) that set constants (now / empty); idempotent, no read-derived value'),
    'apps/accounts/credential_revocation_helpers.py::revoke_reset_envelopes::update#1': (
        'b0c8635621895e567fc65f7b3aa7678822eb41d45789e304060c656a6be6b0b2',
        'single-row UPDATE by pk setting constants and generation=F("generation")+1 (atomic in SQL); a repeat only bumps the counter further'),
    'apps/accounts/login_code_flow.py::issue::save#1': (
        '6df2e019e2700568b1b93bb0a3b6c912a1089a4af4ebbb9c68fdfd68e2457a98',
        'resend() calls it with the MFAChallenge fetched select_for_update inside @transaction.atomic, and the other caller issues for a challenge created in the same request; the resends count therefore derives from a locked row'),
    'apps/accounts/management/commands/login_security.py::Command._allow::save#1': (
        'f74bef5620b0b5a5a0de61644a1de0e075de82939d65361a490caf49485b4a13',
        'IPAccessRule.get_or_create(cidr) is serialised by the unique constraint on cidr; the existing-row branch sets constants (IP_ALLOW, expires_at None, note) so interleaved runs converge on the same row state'),
    'apps/accounts/management/commands/provision_native_app_registrations.py::Command.handle::create#1': (
        '4b7ef5dc3e63a7b210b1821e7c33cfc41a3c108ced78212c906b9fd53e84da3e',
        'exists()-then-create race is closed by the uniq_native_app_registration_scope unique constraint (makerspace, app_id, platform, environment, nulls_distinct=False): a duplicate create raises IntegrityError instead of inserting a second row'),
    'apps/accounts/mfa_challenge_factors.py::_totp::save#1': (
        '21cc64f5f160ec6f56cab3784d2fd602da70145b789f4d971404aa64f9909241',
        'only reached from mfa_challenges flows after _locked() took select_for_update on the User, the UserMFA row and the MFAChallenge; last_step replay guard is therefore compared and written under the UserMFA row lock'),
    'apps/accounts/mfa_challenges.py::enroll::save#1': (
        'df3c6c31c08121e2ef4828489a7cd56700d93b05f690c0a5b3e6557df199aaa9',
        'challenge comes from _locked() (select_for_update on User, UserMFA and MFAChallenge) inside @transaction.atomic; pending_secret is set once under that lock'),
    'apps/accounts/mfa_challenges.py::start::create#1': (
        '7a6ca278f6edce46dd6ae9f9d2f7d1b74582039a5e3548155cce7ddaa4997d28',
        'user locked via lock_session_user in @transaction.atomic; UserMFA.get_or_create is keyed on the one-to-one user; MFAChallenge is a new row with a random token_digest'),
    'apps/accounts/mfa_grace.py::close_grace::create#1': (
        '0cec1401eddfc1f2a0fb233df6a40ca3a5c5a051067b9b7a45fcfed0a2baaefc',
        'StaffMfaGrace.create is guarded by the user-keyed unique row with an IntegrityError catch; the ends_at write is max(now, started_at+1us) from immutable started_at, idempotent under interleaving'),
    'apps/accounts/mfa_recovery.py::reset_superadmin_mfa::save#1': (
        '056f1fbc8e119c002575a3fc591eb6ec3307b6ff542c78d8d33876ced245bc77',
        'User fetched select_for_update inside @transaction.atomic; the UserMFA reset writes constants (empty secret, -1, new uuid version)'),
    'apps/accounts/superadmin_recovery.py::recover::create#1': (
        'b26a5878b10ca540efbb281b465516ce0ebf01562ffbd008a92e326044e94d1c',
        'User is re-read select_for_update inside @transaction.atomic; the link row is new, with a random unique digest'),
    'apps/accounts/mfa_reset.py::_clear::get_or_create#1': (
        '30328a4b6bb45fbc428b89bdbc777b9a7a883998611022255080a1bcff94f726',
        'User and UserMFA rows both taken select_for_update inside transaction.atomic before the reset constants are written'),
    'apps/accounts/models_attestation.py::PlatformAttestationSettings.load::get_or_create#1': (
        '567abd3c94dc4a90d843e80fdd7ea2d0783a2d6fdc377d46b08f10d2eaf489d1',
        'singleton get_or_create(pk=1): the primary key is the unique key, a losing concurrent creator gets the existing row via IntegrityError handling in get_or_create'),
    'apps/accounts/models_pii_access.py::PlatformPiiAccessGrant.save::save#1': (
        'ea20ecd4b41c8a6fe6446902c8e07a18285a932f4917d607c361bf1bfb31f2c8',
        'update path is only reached from pii_access._close, whose callers close_grant and sweep_expired hold select_for_update on the grant row; the stored closed_at guard therefore reads under that lock'),
    'apps/accounts/models_social.py::PlatformSocialAuthSettings.load::get_or_create#1': (
        '567abd3c94dc4a90d843e80fdd7ea2d0783a2d6fdc377d46b08f10d2eaf489d1',
        'singleton get_or_create(pk=1): the primary key is the unique key, so only one row can ever exist'),
    'apps/accounts/passkeys/services.py::finish_registration::create#1': (
        '80f6d9efa53c0df78488ec0a371d90dfe49457ec28d1aa6cd0d4561466d6667a',
        'User and UserMFA rows are taken select_for_update in transaction.atomic; passkey count/limit and duplicate credential_id are checked under that lock and credential_id is unique'),
    'apps/accounts/passkeys/services.py::finish_registration::get_or_create#1': (
        '80f6d9efa53c0df78488ec0a371d90dfe49457ec28d1aa6cd0d4561466d6667a',
        'User and UserMFA rows are taken select_for_update in transaction.atomic; passkey count/limit and duplicate credential_id are checked under that lock and credential_id is unique'),
    'apps/accounts/passkeys/services.py::remove::get_or_create#1': (
        'e417313de62b33ce4cf71c7f09c53aa741a9ad10da9c9a2d187658d63e2c78c2',
        'User, the WebAuthnCredential row and UserMFA are all select_for_update inside transaction.atomic before the last-factor check and delete'),
    'apps/accounts/pii_access.py::_close::save#1': (
        'cb6668fcd6dd7a1c22f31d20b3dbfe756c2ef48f8be972aab70f6830205ea502',
        'called only from close_grant (grant re-read select_for_update, atomic) and sweep_expired (select_for_update per grant in atomic); writes the closed_at/close_reason pair once under the row lock'),
    'apps/accounts/reauthentication.py::stamp::save#1': (
        '9d98c710414a2b785bed35fd62f2952b59ee8af66852c49b01d63fb1b39ac707',
        'ReauthenticationSession is one row per browser session (get_or_create on session_id, owner re-checked); the save writes the current auth versions and now, so interleaved stamps for one session converge on the latest values'),
    'apps/accounts/reauthentication_factors.py::start_factor::save#1': (
        'f431616da699abbb98d535da86334f23718bfff528e5a878763be4c3941b242e',
        'User fetched select_for_update inside transaction.atomic; the challenge is created in this request by _new and saved before the lock is released'),
    'apps/accounts/reauthentication_factors.py::start_factor::save#2': (
        'f431616da699abbb98d535da86334f23718bfff528e5a878763be4c3941b242e',
        'User fetched select_for_update inside transaction.atomic; the challenge is created in this request by _new and saved before the lock is released'),
    'apps/accounts/reauthentication_phone.py::start::save#1': (
        '233b4dc55b5aeb71c3f3479009c7a97f4b9e06dbe05db7119b5bfb48dfe718d0',
        'the intent row is created by _new in this same request and only this request holds its raw token, so no other writer can reach it when the phone_challenge_id is stored'),
    'apps/accounts/saved_details/assets.py::complete_resume::save#1': (
        '4a291fd6114f26177d3fc9d9ee56501c9e2ad50d32d247ce3d79113e2bc18707',
        'runs inside account_write plus require_owner(lock=True) (select_for_update on the User) and owned_asset(lock=True) (select_for_update on MemberSavedAsset); version is checked with require_version under the lock'),
    'apps/accounts/saved_details/assets.py::create_resume::create#1': (
        '13bdcb0f314a29ced38d489940a1e0c29f4476747cf319bf0e95d53b63ddcbac',
        'account_write plus User select_for_update; the quota sum and the new MemberSavedAsset insert happen under that per-account lock, and the replay receipt makes the operation idempotent'),
    'apps/accounts/saved_details/assets.py::delete_resume::save#1': (
        'e86a9f54f4f69ec27681d065756211b7f4be81ce16e008df8180d8040e42c5c3',
        'account_write, User select_for_update, owned_asset(lock=True) and MemberSavedDetail select_for_update with a version check before any state change'),
    'apps/accounts/saved_details/assets.py::delete_resume::save#2': (
        'e86a9f54f4f69ec27681d065756211b7f4be81ce16e008df8180d8040e42c5c3',
        'account_write, User select_for_update, owned_asset(lock=True) and MemberSavedDetail select_for_update with a version check before any state change'),
    'apps/accounts/saved_details/assets.py::validate_resume::save#1': (
        'd6e914ddf927714cc0a3ff9a62a9c5ae0a5e1603463982467d9408508d5e548e',
        'both phases run under account_write with require_owner(lock=True) and owned_asset(lock=True); the claim_uuid is re-checked under the lock before the result is applied'),
    'apps/accounts/saved_details/exports.py::build_export::create#1': (
        '5c03eab0a1662052bca0d323d013a435918d292829931b7e55ddd4c017438d44',
        'claim phase takes account_write, User select_for_update and the job row select_for_update, re-checks state/started_at, and stamps a fresh claim_uuid; completion re-checks the claim'),
    'apps/accounts/saved_details/exports.py::build_export::save#1': (
        '5c03eab0a1662052bca0d323d013a435918d292829931b7e55ddd4c017438d44',
        'claim phase takes account_write, User select_for_update and the job row select_for_update, re-checks state/started_at, and stamps a fresh claim_uuid; completion re-checks the claim'),
    'apps/accounts/saved_details/exports.py::build_export::save#2': (
        '5c03eab0a1662052bca0d323d013a435918d292829931b7e55ddd4c017438d44',
        'claim phase takes account_write, User select_for_update and the job row select_for_update, re-checks state/started_at, and stamps a fresh claim_uuid; completion re-checks the claim'),
    'apps/accounts/saved_details/exports.py::create_export::create#1': (
        '430b116f696694c90f57150d323f87615f466270830b14460d46986fa9a6dfc2',
        'account_write plus User select_for_update; the pending-export check and the job insert both occur under that per-account lock'),
    'apps/accounts/saved_details/intents.py::apply_intent::save#1': (
        '6c8a6d353a0d0614fa70341e756a78e55d16ae2136520f5214c7228872fbf4f6',
        'every branch re-reads the SavedDetailUpdateIntent with select_for_update after account_write and User select_for_update, then re-checks state == pending'),
    'apps/accounts/saved_details/intents.py::apply_intent::save#2': (
        '6c8a6d353a0d0614fa70341e756a78e55d16ae2136520f5214c7228872fbf4f6',
        'every branch re-reads the SavedDetailUpdateIntent with select_for_update after account_write and User select_for_update, then re-checks state == pending'),
    'apps/accounts/saved_details/intents.py::apply_intent::save#3': (
        '6c8a6d353a0d0614fa70341e756a78e55d16ae2136520f5214c7228872fbf4f6',
        'every branch re-reads the SavedDetailUpdateIntent with select_for_update after account_write and User select_for_update, then re-checks state == pending'),
    'apps/accounts/saved_details/intents.py::insert_prepared_locked::save#1': (
        '8078ae655d9eddaa2a95d51c3f89525c7c66d89822003e11d85a71adbd5fc695',
        "force_insert of a new intent with a pre-minted id inside the caller's atomic block, after the caller took the account/event fences (checked via locks.account_ids); not an update of any shared row"),
    'apps/accounts/saved_details/lifecycle.py::expire_exports::save#1': (
        'c22a82c6b3c7da154118c87201a9ac2a9a071d62e959ad5a284d1ae15301f7cb',
        'per job: account_write, User select_for_update and the job row select_for_update, state re-checked before the write'),
    'apps/accounts/saved_details/lifecycle.py::expire_intents_and_receipts::save#1': (
        '9e7789ea1f74398940ba367509766adb3ec11dea77f6f5d2356f8a8cc0fc3f5a',
        'per intent: account_write, User and intent select_for_update, state re-checked; the receipt purge is a delete under account_write'),
    'apps/accounts/saved_details/lifecycle.py::run_object_cleanup::save#1': (
        '0ff6651e3a4ac537430121b2189aefc8824c31db11fc1533eb3c60b3cea39980',
        'receipt writes are constant timestamps set by pk (idempotent); the asset state flip runs under account_write with User and asset select_for_update filtered on state=deleting'),
    'apps/accounts/saved_details/resume_retirement.py::retire_unreferenced_resumes::create#1': (
        '03b280d15cc3adc9f3848355c9793432b425f1bbab4d97d32d66543cb166c704',
        'account_write plus require_owner(lock=True) and MemberSavedAsset select_for_update; the selection is re-validated by version under the lock'),
    'apps/accounts/saved_details/resume_retirement.py::retire_unreferenced_resumes::save#1': (
        '03b280d15cc3adc9f3848355c9793432b425f1bbab4d97d32d66543cb166c704',
        'account_write plus require_owner(lock=True) and MemberSavedAsset select_for_update; the selection is re-validated by version under the lock'),
    'apps/accounts/saved_details/workflow.py::change_detail::save#1': (
        '609845b41400dcc5d601219fbc9b114c4499ce5ce1e19579c3edfc7c8e8685c3',
        'account_write plus User select_for_update; the detail row is select_for_update and expected_version is verified before the increment'),
    'apps/accounts/saved_details/workflow.py::put_locked::save#1': (
        '26770028e225ffcff8038971b6f5ba484252fdb31a6e6037055a062dd8ff0a4d',
        'only called from change_detail under account_write and the User lock; the MemberSavedDetail row is select_for_update and expected_version is checked before version += 1'),
    'apps/accounts/security_alerts.py::account_locked::create#1': (
        '2615f96ace4cfebf57672de36abf0d145dcea69bb1095efbd896d62d1ae754a1',
        'append-only SecurityAlert insert; the sent_at window is only an anti-spam throttle, a concurrent duplicate sends one extra notice and corrupts no counter or state'),
    'apps/accounts/security_alerts.py::new_device::create#1': (
        '92fb7023f184bd01739fca1131dd5a63f77e5030a0369cab1f7db314ef4031eb',
        'append-only SecurityAlert insert with no value derived from an earlier read'),
    'apps/accounts/security_alerts.py::on_mfa_changed::create#1': (
        '756ffed807593bea85e0094c09e88c7709ef9c5c150b656d8ef3f86c8d94666e',
        'append-only SecurityAlert insert with no value derived from an earlier read'),
    'apps/accounts/security_alerts.py::password_changed::create#1': (
        '2d85353ca4121b232caa8da5607d77a79ce81ffb844a6d655d1aaa6d9f0c4405',
        'append-only SecurityAlert insert with no value derived from an earlier read'),
    'apps/accounts/serializers_payload.py::user_payload._entry::update#1': (
        'e57ecadd91fa59af9c3d7b6661315ad03f4831e4b0aab4741a530177d8ae40f3',
        'false positive: entry.update(...) mutates a local dict built for the response, not a model or queryset'),
    'apps/accounts/services_claim.py::consume_claim_code::save#1': (
        'a71e39836d3605c7b6325f12847da8785fbb932b7701808e66465a6616c21cf5',
        'MemberClaimCode fetched select_for_update inside transaction.atomic; failed_attempts and consumed_at are written from that locked row'),
    'apps/accounts/services_claim.py::issue_claim_code::create#1': (
        'a346cf7ce7e555925836d64de461d0bb984bc204ca1ce656117c3917f6941e18',
        'runs in transaction.atomic after lock_and_validate_staff_authority and _locked_target (locked membership); inserts a new code row'),
    'apps/accounts/services_device_tokens.py::issue_device_token_pair::create#1': (
        '2c790322a727c62750d3d2f4e2bae875607429124db4e10326774cfe5f83e088',
        '@transaction.atomic; user locked via lock_session_user and DeviceGrant (and DeviceRefreshFamily when rotating) fetched select_for_update before the new family/token rows are inserted'),
    'apps/accounts/services_native_apps.py::revoke_registration::update#1': (
        '111e2e54384650bdd61ddebe56a312f237b4b802564fb234d498742ece3eb323',
        '@transaction.atomic; NativeAppRegistration re-fetched select_for_update; grant/family updates set constants (REVOKED, now) so they are idempotent'),
    'apps/accounts/services_password_reset.py::_lock_or_create::create#1': (
        'de1149d9aad645279d0d6866e44556fab12122524a21f0eca40bc7e3c4883645',
        'one envelope per user: select_for_update first, then create guarded by the user-keyed unique constraint with an IntegrityError fallback that re-fetches under select_for_update'),
    'apps/accounts/services_password_reset.py::_reenter_pending::save#1': (
        'bea5b383d767a0910d922400bc9a6c8d71a0b73727d71a52627caf8ad24f66d4',
        'only called from request_password_reset with the envelope returned by _lock_or_create (select_for_update) inside recovery_transaction, so generation += 1 derives from a locked row'),
    'apps/accounts/services_password_reset.py::request_password_reset::save#1': (
        'bf532ef97eb0e262219881230d3abed3d0b2ca7ea0a1759c10dc139b27625e9e',
        'recovery_transaction plus lock_recovery_account (user lock) and the envelope from _lock_or_create (select_for_update); the cooldown check and writes happen under those locks'),
    'apps/accounts/services_password_reset_confirmation.py::_discard_locked::save#1': (
        '61f8ab60a2803fa36d4ab1ebe2d481dc0b825dea0a1d9d2afa42aca574180acf',
        'helper named for its contract: only called with the envelope fetched select_for_update inside confirm_password_reset'),
    'apps/accounts/services_password_reset_confirmation.py::confirm_password_reset::save#1': (
        '9d5e91393a8ccc05f30a39034c4ca1ebc0e4a8687e61940ca16cb0a1f6b1c73d',
        'user locked via lock_recovery_account then PasswordResetEnvelope select_for_update inside recovery_transaction; attempts and terminal state are written from the locked row'),
    'apps/accounts/services_password_reset_confirmation.py::confirm_password_reset::save#2': (
        '9d5e91393a8ccc05f30a39034c4ca1ebc0e4a8687e61940ca16cb0a1f6b1c73d',
        'user locked via lock_recovery_account then PasswordResetEnvelope select_for_update inside recovery_transaction; attempts and terminal state are written from the locked row'),
    'apps/accounts/services_password_reset_confirmation.py::confirm_password_reset::save#3': (
        '9d5e91393a8ccc05f30a39034c4ca1ebc0e4a8687e61940ca16cb0a1f6b1c73d',
        'user locked via lock_recovery_account then PasswordResetEnvelope select_for_update inside recovery_transaction; attempts and terminal state are written from the locked row'),
    'apps/accounts/services_password_reset_drain.py::_finish_claimed_terminal::update#1': (
        '11148e42cdb7fa3d0ae243ab1e48ae1ebb9146a42fc3d189fce919dfe3abade2',
        'single conditional UPDATE fenced on pk, claim generation and status=CLAIMED, setting constants; a stale worker matches zero rows'),
    'apps/accounts/services_password_reset_drain.py::claim_pending_envelopes::save#1': (
        '3671a5b621fe86a18306742da881a1680001e85425a2534978df77baa67beb55',
        'rows chosen with select_for_update(skip_locked=True) inside transaction.atomic, so two workers can never claim the same envelope; generation += 1 derives from the locked row'),
    'apps/accounts/services_password_reset_drain.py::finalize_delivery::update#1': (
        '8c43dac9b1902aa7bb705bf6a8124d5ac9b3455afe6713c273835105f2219246',
        'conditional UPDATEs fenced on pk, claim generation and status=DELIVERING setting constants; a stale or superseded claim matches zero rows'),
    'apps/accounts/services_password_reset_drain.py::finalize_delivery::update#2': (
        '8c43dac9b1902aa7bb705bf6a8124d5ac9b3455afe6713c273835105f2219246',
        'conditional UPDATEs fenced on pk, claim generation and status=DELIVERING setting constants; a stale or superseded claim matches zero rows'),
    'apps/accounts/services_refresh_tokens.py::rotate_refresh_token::get_or_create#1': (
        '18c9a2299eb4b37c7ee32367f32d943ce0af5729e70736b1ae7b6b26da033cbb',
        'user select_for_update(no_key) and OutstandingToken select_for_update inside transaction.atomic; BlacklistedToken.get_or_create on the one-to-one token returns created=False for a second rotation, which is refused'),
    'apps/accounts/services_registration.py::issue_challenge::create#1': (
        '7bb0c59ec32857c2d1eb4b78a0e9af193fabbb741b4300d08fe0baa7006904a4',
        'User locked select_for_update inside transaction.atomic; the cooldown check, prior-challenge consume and new EmailVerificationChallenge insert all happen under that user lock'),
}

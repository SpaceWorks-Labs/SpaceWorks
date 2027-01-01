"""D03 per-site review, lane A (apps a-l), decision 827: exact key -> (AST fingerprint, site-specific reason)."""
EXEMPTIONS = {
    'apps/accounts/account_deletion_credentials.py::revoke::save#1': (
        'ac745cdcaa7364ea2af4ef6c083598dbbb1a3539cf6fb2732bef2b24decb143e',
        'credential_generation bump and envelope/token writes run on the user row that the caller account_deletion (atomic block, line 119) loaded with select_for_update(no_key=True); concurrent runs serialise on that row lock'),
    'apps/accounts/account_deletion_credentials.py::revoke::update#1': (
        'ac745cdcaa7364ea2af4ef6c083598dbbb1a3539cf6fb2732bef2b24decb143e',
        'credential_generation bump and envelope/token writes run on the user row that the caller account_deletion (atomic block, line 119) loaded with select_for_update(no_key=True); concurrent runs serialise on that row lock'),
    'apps/accounts/account_merge.py::_merge::save#1': (
        '570995d371915af2d57c875dea4db30ccd168cc888f00c443dc1fc803c5d9f67',
        'intent saved is the AccountMergeIntent returned by locked_intent (select_for_update) inside @transaction.atomic, and both User rows are re-fetched select_for_update before any write; merge runs once per locked intent'),
    'apps/accounts/account_merge.py::_walk::update#1': (
        '7f75abcf11d7a1844a37184982e94a85e4b07f7eb2f8922402636078137e914e',
        're-pointing updates set the column to the constant survivor_id (idempotent, no read-derived value) under _merge, which holds select_for_update on survivor and source users plus the makerspaces'),
    'apps/accounts/account_merge.py::_walk::update#2': (
        '7f75abcf11d7a1844a37184982e94a85e4b07f7eb2f8922402636078137e914e',
        're-pointing updates set the column to the constant survivor_id (idempotent, no read-derived value) under _merge, which holds select_for_update on survivor and source users plus the makerspaces'),
    'apps/accounts/account_merge_proofs.py::_close::save#1': (
        'def252dc08f866996b9f0ddb48f69f121e5b685aad3f4315c7120a1b41118740',
        'only called with an intent obtained from locked_intent/select_for_update (start, prove, count_failure paths); writes constant state/digest values'),
    'apps/accounts/account_merge_proofs.py::count_failure::save#1': (
        'b84572389b3c7c93492a97a558fd34d233759d930945599414a26d529267cfae',
        'attempts += 1 on the intent that prove() fetched via locked_intent (select_for_update) in its atomic block; the passkey caller also passes a locked intent'),
    'apps/accounts/account_merge_proofs.py::prove::save#1': (
        '47c0c1c31419b32d2862ece18afbc09759f4f33bf0bc82ce3b59238a20f5e26f',
        'intent comes from locked_intent (select_for_update, line 87) inside transaction.atomic, so state/proved_at writes serialise per intent row'),
    'apps/accounts/account_merge_proofs.py::resend::save#1': (
        'ef9911cb2415bc906361fcaf6064d9f7ae105a9f593c4ad9b8012e2a5a9f54b3',
        'intent from locked_intent (select_for_update) in atomic block; resends += 1 is derived from the locked row, so two resends cannot both read the same count'),
    'apps/accounts/account_merge_proofs.py::start::create#1': (
        '335682996c6a15bce34abf00011fd7fb44720501156f313dba0a1f45f4dad32e',
        'insert of a brand-new AccountMergeIntent row not visible to others; open intents of the survivor are cancelled under select_for_update first, and a duplicate open intent would only be an extra independent proof attempt (each merge targets one locked intent id)'),
    'apps/accounts/account_merge_shell.py::shell::update#1': (
        '9b4ede6b5ed572d45a339ef46e4e2c46c3fb662c5faf006936f1750095a6cd49',
        'updates the source User shell loaded under select_for_update in _merge; credential_generation+1 derives from that locked row, run once per merge'),
    'apps/accounts/account_merge_shell.py::shell::update#2': (
        '9b4ede6b5ed572d45a339ef46e4e2c46c3fb662c5faf006936f1750095a6cd49',
        'updates the source User shell loaded under select_for_update in _merge; credential_generation+1 derives from that locked row, run once per merge'),
    'apps/accounts/account_merge_walk.py::revoke_loser::update#1': (
        '3e736d49435a24c21f46894e88bfb1d67842384ab5fb802451e50b001b672dde',
        'sets constants (revoked/inactive flags) on a single pk, idempotent; only called from _walk inside _merge which locks both users'),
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
        'd54900c11ce3a2fd6908027703576772232754605249ce0954ee6981a9c81ed5',
        'both row (PasswordResetEnvelope) and user come from recovery_locks.locked_proof, which re-fetches the envelope with select_for_update and the user with select_for_update(no_key=True) inside the atomic block'),
    'apps/accounts/account_restore_email.py::confirm_email::save#2': (
        'd54900c11ce3a2fd6908027703576772232754605249ce0954ee6981a9c81ed5',
        'both row (PasswordResetEnvelope) and user come from recovery_locks.locked_proof, which re-fetches the envelope with select_for_update and the user with select_for_update(no_key=True) inside the atomic block'),
    'apps/accounts/account_restore_social.py::start_social::create#1': (
        '1c0fa23cff6247f34ed6ec18e92fa33ae854dd63aa3efb02f44f4df00361a319',
        'insert of a brand-new AccountRestoreIntent keyed by a fresh random token_digest (secrets.token_urlsafe); the row is invisible to any other writer until committed'),
    'apps/accounts/admin.py::UserAdmin.restrict_access::save#1': (
        '5d856c78f60b5b18a86fe3cb0850554a33fdaf5c2dc197c2899db4a7f0bac679',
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
        'bcf9dae72115f30698a5b8c97383d9b05d95b79997f0ad0922d4010a3ed86d76',
        'not a SQL write: execute() flushes a Redis pipeline whose only mutation is the atomic HINCRBY counter plus EXPIRE; no read-derived value'),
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
        '3560e951a50ab812707842b73f82b586ce12481362d1caef24504be32c1be372',
        'only reached from mfa_challenges flows after _locked() took select_for_update on the User, the UserMFA row and the MFAChallenge; last_step replay guard is therefore compared and written under the UserMFA row lock'),
    'apps/accounts/mfa_challenges.py::enroll::save#1': (
        'df3c6c31c08121e2ef4828489a7cd56700d93b05f690c0a5b3e6557df199aaa9',
        'challenge comes from _locked() (select_for_update on User, UserMFA and MFAChallenge) inside @transaction.atomic; pending_secret is set once under that lock'),
    'apps/accounts/mfa_challenges.py::start::create#1': (
        '76146edca4ce8333412e2f8ddc36122e30690aeb0463b2acdfc3dc3a19cc20bc',
        'user locked via lock_session_user in @transaction.atomic; UserMFA.get_or_create is keyed on the one-to-one user; MFAChallenge is a new row with a random token_digest'),
    'apps/accounts/mfa_grace.py::close_grace::create#1': (
        '0cec1401eddfc1f2a0fb233df6a40ca3a5c5a051067b9b7a45fcfed0a2baaefc',
        'StaffMfaGrace.create is guarded by the user-keyed unique row with an IntegrityError catch; the ends_at write is max(now, started_at+1us) from immutable started_at, idempotent under interleaving'),
    'apps/accounts/mfa_recovery.py::reset_superadmin_mfa::save#1': (
        'bf4dd529b663f98cfc5d6961972da4e7ad45e4dd7ae2b68e252867484fc267a7',
        'User fetched select_for_update inside @transaction.atomic; the UserMFA reset writes constants (empty secret, -1, new uuid version)'),
    'apps/accounts/superadmin_recovery.py::recover::create#1': (
        'b26a5878b10ca540efbb281b465516ce0ebf01562ffbd008a92e326044e94d1c',
        'User is re-read select_for_update inside @transaction.atomic; the link row is new, with a random unique digest'),
    'apps/accounts/mfa_reset.py::_clear::get_or_create#1': (
        'fe5279b182590d1cffb31c5e3b2d82ae1a3968d73f44ea3a5b0d9092fb0e1dc4',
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
        '75d04965ee63f7a29dd8658437a5de2a4a66804c385d060d19de17a75e0c7605',
        'User and UserMFA rows are taken select_for_update in transaction.atomic; passkey count/limit and duplicate credential_id are checked under that lock and credential_id is unique'),
    'apps/accounts/passkeys/services.py::finish_registration::get_or_create#1': (
        '75d04965ee63f7a29dd8658437a5de2a4a66804c385d060d19de17a75e0c7605',
        'User and UserMFA rows are taken select_for_update in transaction.atomic; passkey count/limit and duplicate credential_id are checked under that lock and credential_id is unique'),
    'apps/accounts/passkeys/services.py::remove::get_or_create#1': (
        '79b2a1ada556831fa72ce8cb801c1de86e48bb859bb8440be658a33ec00e8cf9',
        'User, the WebAuthnCredential row and UserMFA are all select_for_update inside transaction.atomic before the last-factor check and delete'),
    'apps/accounts/pii_access.py::_close::save#1': (
        'f6a67b1dd263574b21ba0199763986e4f979bfcb8f6e72e0350dd45ce5fe608d',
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
        '3fb709d2530051a58d8ad77687da34a5dd0504dc915a29c0a25a4f9585c62a0c',
        'account_write, User select_for_update, owned_asset(lock=True) and MemberSavedDetail select_for_update with a version check before any state change'),
    'apps/accounts/saved_details/assets.py::delete_resume::save#2': (
        '3fb709d2530051a58d8ad77687da34a5dd0504dc915a29c0a25a4f9585c62a0c',
        'account_write, User select_for_update, owned_asset(lock=True) and MemberSavedDetail select_for_update with a version check before any state change'),
    'apps/accounts/saved_details/assets.py::validate_resume::save#1': (
        'd6e914ddf927714cc0a3ff9a62a9c5ae0a5e1603463982467d9408508d5e548e',
        'both phases run under account_write with require_owner(lock=True) and owned_asset(lock=True); the claim_uuid is re-checked under the lock before the result is applied'),
    'apps/accounts/saved_details/exports.py::build_export::create#1': (
        '18cbe48cc1ff3da55851ebfb4c08630255a3d3a1db5a500226dfd1531aa0df4a',
        'claim phase takes account_write, User select_for_update and the job row select_for_update, re-checks state/started_at, and stamps a fresh claim_uuid; completion re-checks the claim'),
    'apps/accounts/saved_details/exports.py::build_export::save#1': (
        '18cbe48cc1ff3da55851ebfb4c08630255a3d3a1db5a500226dfd1531aa0df4a',
        'claim phase takes account_write, User select_for_update and the job row select_for_update, re-checks state/started_at, and stamps a fresh claim_uuid; completion re-checks the claim'),
    'apps/accounts/saved_details/exports.py::build_export::save#2': (
        '18cbe48cc1ff3da55851ebfb4c08630255a3d3a1db5a500226dfd1531aa0df4a',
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
        'eef9e026613822e17357055b4482c62a69e60fb6333ca7593a32900ebb52a47d',
        'per job: account_write, User select_for_update and the job row select_for_update, state re-checked before the write'),
    'apps/accounts/saved_details/lifecycle.py::expire_intents_and_receipts::save#1': (
        '26bdb9a31c3d12069fb875596d7fa99aaf17ea497f51f2c528ac943cc2d7eb41',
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
        'c1930be18c9bd8277928eb06f94c3360325e9fb1ed735404bc2c473b99f86ece',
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
        'a356ecc3294f5f0eec1d3a90314743b8dc6d597a4cf0199e015d3ead9d87f9fa',
        'MemberClaimCode fetched select_for_update inside transaction.atomic; failed_attempts and consumed_at are written from that locked row'),
    'apps/accounts/services_claim.py::issue_claim_code::create#1': (
        '21f75e88fcba314be8d80ed55fcd133c34eb66d48614fc6de193513faf762171',
        'runs in transaction.atomic after lock_and_validate_staff_authority and _locked_target (locked membership); inserts a new code row'),
    'apps/accounts/services_device_tokens.py::issue_device_token_pair::create#1': (
        '2c790322a727c62750d3d2f4e2bae875607429124db4e10326774cfe5f83e088',
        '@transaction.atomic; user locked via lock_session_user and DeviceGrant (and DeviceRefreshFamily when rotating) fetched select_for_update before the new family/token rows are inserted'),
    'apps/accounts/services_native_apps.py::revoke_registration::update#1': (
        '3f56502c1dc2fda20ea4da8963c201426157fe6619a598690657f8591212aba3',
        '@transaction.atomic; NativeAppRegistration re-fetched select_for_update; grant/family updates set constants (REVOKED, now) so they are idempotent'),
    'apps/accounts/services_password_reset.py::_lock_or_create::create#1': (
        'de1149d9aad645279d0d6866e44556fab12122524a21f0eca40bc7e3c4883645',
        'one envelope per user: select_for_update first, then create guarded by the user-keyed unique constraint with an IntegrityError fallback that re-fetches under select_for_update'),
    'apps/accounts/services_password_reset.py::_reenter_pending::save#1': (
        'bea5b383d767a0910d922400bc9a6c8d71a0b73727d71a52627caf8ad24f66d4',
        'only called from request_password_reset with the envelope returned by _lock_or_create (select_for_update) inside recovery_transaction, so generation += 1 derives from a locked row'),
    'apps/accounts/services_password_reset.py::request_password_reset::save#1': (
        '905ce549e1fe61776136eab81dfc330d9818c33dc835cf508593dcf9121d2e31',
        'recovery_transaction plus lock_recovery_account (user lock) and the envelope from _lock_or_create (select_for_update); the cooldown check and writes happen under those locks'),
    'apps/accounts/services_password_reset_confirmation.py::_discard_locked::save#1': (
        '61f8ab60a2803fa36d4ab1ebe2d481dc0b825dea0a1d9d2afa42aca574180acf',
        'helper named for its contract: only called with the envelope fetched select_for_update inside confirm_password_reset'),
    'apps/accounts/services_password_reset_confirmation.py::confirm_password_reset::save#1': (
        '59a6750fc3f6dd858c04b596649bb4cb6e1938977d1b295685e5126343d9ec1c',
        'user locked via lock_recovery_account then PasswordResetEnvelope select_for_update inside recovery_transaction; attempts and terminal state are written from the locked row'),
    'apps/accounts/services_password_reset_confirmation.py::confirm_password_reset::save#2': (
        '59a6750fc3f6dd858c04b596649bb4cb6e1938977d1b295685e5126343d9ec1c',
        'user locked via lock_recovery_account then PasswordResetEnvelope select_for_update inside recovery_transaction; attempts and terminal state are written from the locked row'),
    'apps/accounts/services_password_reset_confirmation.py::confirm_password_reset::save#3': (
        '59a6750fc3f6dd858c04b596649bb4cb6e1938977d1b295685e5126343d9ec1c',
        'user locked via lock_recovery_account then PasswordResetEnvelope select_for_update inside recovery_transaction; attempts and terminal state are written from the locked row'),
    'apps/accounts/services_password_reset_drain.py::_finish_claimed_terminal::update#1': (
        '11148e42cdb7fa3d0ae243ab1e48ae1ebb9146a42fc3d189fce919dfe3abade2',
        'single conditional UPDATE fenced on pk, claim generation and status=CLAIMED, setting constants; a stale worker matches zero rows'),
    'apps/accounts/services_password_reset_drain.py::claim_pending_envelopes::save#1': (
        '45e72c7736af12fcd4970bf7e6fecf064a68f572a76b64fcc90daed507785009',
        'rows chosen with select_for_update(skip_locked=True) inside transaction.atomic, so two workers can never claim the same envelope; generation += 1 derives from the locked row'),
    'apps/accounts/services_password_reset_drain.py::finalize_delivery::update#1': (
        '02fb72365b0e371e35f25b15dc63daba02b83245af4434b27e077782931398e2',
        'conditional UPDATEs fenced on pk, claim generation and status=DELIVERING setting constants; a stale or superseded claim matches zero rows'),
    'apps/accounts/services_password_reset_drain.py::finalize_delivery::update#2': (
        '02fb72365b0e371e35f25b15dc63daba02b83245af4434b27e077782931398e2',
        'conditional UPDATEs fenced on pk, claim generation and status=DELIVERING setting constants; a stale or superseded claim matches zero rows'),
    'apps/accounts/services_refresh_tokens.py::rotate_refresh_token::get_or_create#1': (
        '18c9a2299eb4b37c7ee32367f32d943ce0af5729e70736b1ae7b6b26da033cbb',
        'user select_for_update(no_key) and OutstandingToken select_for_update inside transaction.atomic; BlacklistedToken.get_or_create on the one-to-one token returns created=False for a second rotation, which is refused'),
    'apps/accounts/services_registration.py::issue_challenge::create#1': (
        'cac4d0f07ae5d33024f94f8bba00478dc76f5b4975b44c5e5a918d2b28a64668',
        'User locked select_for_update inside transaction.atomic; the cooldown check, prior-challenge consume and new EmailVerificationChallenge insert all happen under that user lock'),
}

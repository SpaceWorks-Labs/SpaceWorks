"""D03 per-site review, lane A (apps a-l), decision 827: exact key -> (AST fingerprint, site-specific reason)."""
EXEMPTIONS = {
    'apps/accounts/services_registration.py::register_member::save#1': (
        'cea16bafcc7f597ebc12368d74b671730bfb2323774d7a52a3d56b3d13860adf',
        'existing user fetched select_for_update inside transaction.atomic; the new-user insert runs in a savepoint and an IntegrityError (unique email/username) falls back to re-fetching the winner under select_for_update'),
    'apps/accounts/services_social_identity.py::_explicit_link::create#1': (
        '37493f9c37a93cca62f2e6c48b84cd2695db907757c67389b68665bec5a69e26',
        'User and the (user, provider) SocialIdentity row are select_for_update; the create is guarded by the SocialIdentity unique constraint with IntegrityError mapped to identity_conflict'),
    'apps/accounts/services_social_identity.py::resolve_social_identity::create#1': (
        'e83f2930259551a42e4551a6ecee40524e1ccedf142ba2dd0e81a27476315d59',
        'runs in transaction.atomic with SocialIdentity and matched User fetched select_for_update; creates are guarded by the unique (provider, provider_sub) key with IntegrityError handling'),
    'apps/accounts/services_social_identity.py::resolve_social_identity::save#1': (
        'e83f2930259551a42e4551a6ecee40524e1ccedf142ba2dd0e81a27476315d59',
        'runs in transaction.atomic with SocialIdentity and matched User fetched select_for_update; creates are guarded by the unique (provider, provider_sub) key with IntegrityError handling'),
    'apps/accounts/services_tokens.py::blacklist_device_family::get_or_create#1': (
        'e9511a200f0133bef4e49a30aa317149ef0e4e9fc68281ea7eacf18cb8b2f578',
        '@transaction.atomic and the owning User is taken select_for_update(no_key) first; writes set constants (revoked_at=now) and BlacklistedToken.get_or_create is unique on token'),
    'apps/accounts/services_tokens.py::blacklist_device_family::update#1': (
        'e9511a200f0133bef4e49a30aa317149ef0e4e9fc68281ea7eacf18cb8b2f578',
        '@transaction.atomic and the owning User is taken select_for_update(no_key) first; writes set constants (revoked_at=now) and BlacklistedToken.get_or_create is unique on token'),
    'apps/accounts/services_tokens.py::blacklist_device_family::update#2': (
        'e9511a200f0133bef4e49a30aa317149ef0e4e9fc68281ea7eacf18cb8b2f578',
        '@transaction.atomic and the owning User is taken select_for_update(no_key) first; writes set constants (revoked_at=now) and BlacklistedToken.get_or_create is unique on token'),
    'apps/accounts/services_tokens.py::blacklist_outstanding_tokens::get_or_create#1': (
        '461f58d23ea2b118c59a823bdbfd85210b244fdb01020c6293a3d9d1f4c5d2e9',
        '@transaction.atomic with the User taken select_for_update(no_key) first; BlacklistedToken.get_or_create is unique per token'),
    'apps/accounts/services_tokens.py::revoke_device_grant::update#1': (
        '4621147c066a66ea393129fdba8ede961f1bc0608de213241218bb932cb24fdd',
        '@transaction.atomic with the User taken select_for_update(no_key) first; grant/push updates set constants (REVOKED, inactive) so they are idempotent'),
    'apps/accounts/staff_account_lifecycle.py::_revoke_row::save#1': (
        '16d69dee83669647b4bd8466b47ec372d6a790cf7b48c85d14564a4052f2e6cc',
        'writes the constants status=revoked, revoked_at, revoked_by; both callers hold a lock (revoke: scoped_space and target_row lock=True under staff_write; disable: lock_credentials on the user) and a second run just re-sets revoked'),
    'apps/accounts/staff_account_lifecycle.py::restore::save#1': (
        'c07d8bfec3252c5bcf2381883b2c3aa1d96a583085aec35410eb8072d192f16d',
        'staff_write plus scoped_space(lock=True) and target_row(lock=True); status is checked under the lock before the write'),
    'apps/accounts/staff_invitation_acceptance.py::_challenge::create#1': (
        '764203c923e73e6dbee4c65cb5cf65c175b860f3dcf6e6213a4ab174f8417333',
        'staff_write lock plus _lock_redeemable on the invitation; the cooldown check, consume and the new EmailVerificationChallenge insert run under that lock'),
    'apps/accounts/unification_plan.py::_rows::execute#1': (
        '1f76679034bdf70aa9fca44bece635a2169f7efae486dcb9b2ac5c2c370f5ce3',
        'read-only helper: every caller passes a SELECT statement (cursor.execute with variable SQL only returns rows); nothing is written'),
    'apps/accounts/unification_progress.py::_scalar::execute#1': (
        '12cf7211a68896d8976ada0ab4df256021516149e81ded6174b35063883e42fe',
        'read-only helper: every caller passes a SELECT count(*) statement; nothing is written'),
    'apps/accounts/unification_report_context.py::_rows::execute#1': (
        '1f76679034bdf70aa9fca44bece635a2169f7efae486dcb9b2ac5c2c370f5ce3',
        'read-only helper: every caller passes a SELECT statement; nothing is written'),
    'apps/accounts/username_allocation.py::allocate_staff_username::create#1': (
        '63c2355cfb2e055dbe84ebbf2e8b4bd091bf302503127014147002dbb972e467',
        'each insert runs in its own savepoint and relies on the unique username constraint; a concurrent collision raises IntegrityError and a new random candidate is tried'),
    'apps/accounts/username_allocation.py::allocate_username::create#1': (
        'bb400e5c2b0d454c478d88d60eceed81a3fd31b1e452702d697c5c775741e110',
        'each insert runs in its own savepoint and relies on the unique username constraint; a concurrent collision raises IntegrityError and a new random candidate is tried'),
    'apps/accounts/views_self_service.py::AccountProfileView.patch::save#1': (
        'd495359677d85c2b21ab9ce6b11c9e629b2d3b0f0bfb19fe0e179ede4a603bf3',
        'User fetched select_for_update inside transaction.atomic after the feature gate lock; the partial serializer update is applied to that locked row'),
    'apps/accounts/web_sessions.py::revoke_legacy_session::get_or_create#1': (
        '409a4f52a2995dc1d78657d21fd6255a81dc60f67607f92b5f8d80b6885e862e',
        '@transaction.atomic; User select_for_update(no_key) and OutstandingToken select_for_update first; BlacklistedToken.get_or_create is unique on token'),
    'apps/accounts/web_sessions.py::revoke_session::get_or_create#1': (
        '31b972ab910f38925c1a2daa514d31b7247722a474eb18542baa2d30890964f4',
        '@transaction.atomic; User select_for_update(no_key) and OutstandingToken select_for_update first; BlacklistedToken.get_or_create is unique on token'),
    'apps/admin_api/bulk_import_members_apply.py::apply_members::save#1': (
        '028a803a1192e4f7afe79057d0b2d3e2a8d0185a5876f7cf504bb29892d386b0',
        'row is an ImportedMember built and first saved inside this transaction.atomic (bulk_import_members_apply.py:75-79) so no other writer can see it before commit; the tenant is locked by require_membership_feature_locked at line 58; the quoted lock at line 90 belongs to the update branch only'),
    'apps/admin_api/bulk_import_members_apply.py::apply_members::save#2': (
        '028a803a1192e4f7afe79057d0b2d3e2a8d0185a5876f7cf504bb29892d386b0',
        'row is an ImportedMember built and first saved inside this transaction.atomic (bulk_import_members_apply.py:75-82) so no other writer can see it before commit; the tenant is locked by require_membership_feature_locked at line 58; the quoted lock at line 90 belongs to the update branch only'),
    'apps/admin_api/cloud_work.py::chunk::update#1': (
        '6b5ce2534feaecb32b5f946d7fcc4b3247fdafc5626dcd25270333865bbc341e',
        'single conditional UPDATE ... WHERE pk=job.pk AND status=job.status (cloud_work.py:31) is a database-side compare-and-set that matches nothing if another worker already moved the job, and it writes only constants; the quoted lock at line 52 is on a later path'),
    'apps/admin_api/services_staff.py::attach_staff_membership::get_or_create#1': (
        '8bee119e7fb9470a05bdd0cd8e0fe07abbc9f2789db7291fddbf22b49d314955',
        'the function takes select_for_update (makerspace = Makerspace.objects.select_for_update().get(pk=makerspace.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/admin_api/services_staff.py::attach_staff_membership::update_or_create#1': (
        '8bee119e7fb9470a05bdd0cd8e0fe07abbc9f2789db7291fddbf22b49d314955',
        'the function takes select_for_update (makerspace = Makerspace.objects.select_for_update().get(pk=makerspace.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/admin_api/views_makerspace_profile.py::MakerspaceProfileView._locked_rows::get_or_create#1': (
        'f1910f754fa77fe6bf5fe41217e0ee71f5a161b5e1fdca9ecb7f5f7dfb57c735',
        'MakerspacePaymentSettings.makerspace is a OneToOneField (payments/models_settings.py:34) so concurrent creators converge on one row; lines 68-72 re-check exists() after a validation error; the root locks come after the insert on purpose (comments at lines 55-63) to keep the settings-first lock order'),
    'apps/admin_api/views_makerspaces.py::MakerspaceDetailView.perform_update::save#1': (
        '784d4b44df93bb206bffc966a47b6af67db0110905923d41a57d79dbe0333b85',
        'the function takes select_for_update (serializer.instance = Makerspace.objects.select_for_update().get() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/analytics/db_ddl.py::ensure_functions::execute#1': (
        'e1bfbfa456d4fb31f5dcf234a17fd25a4ed5fc3060477f819d1e90c35e9cbc94',
        'fixed, idempotent DDL (CREATE OR REPLACE of constant function bodies plus REVOKE/GRANT) with no value read from the database; PostgreSQL serialises catalog changes and a repeat yields the same definition'),
    'apps/analytics/grafana_services.py::revoke_token::save#1': (
        '0992e4010c20377ca91458443b5e6413d1316278f8dad07662faf4bc62f0c9ed',
        '_row(scope, lock=True) takes select_for_update on the analytics connection row inside transaction.atomic (and the tenant gate) before the token is cleared'),
    'apps/analytics/grafana_services.py::set_token::save#1': (
        'd52399ea78ffd130487fe213221763b047b4a562034eb5187ee2fcc016c70105',
        '_row(scope, lock=True) takes select_for_update on the connection row inside transaction.atomic; rotated is computed from the locked row'),
    'apps/analytics/grafana_services.py::update::save#1': (
        '231fad0c8ca1c99c3ded779ac1c53ba848e51892e182f4062706d798f3b60c2a',
        '_row(scope, lock=True) select_for_update inside transaction.atomic; changed fields are compared against the locked row before the save'),
    'apps/analytics/migration_acl.py::null_acl_defaults::execute#1': (
        '56c31144692c42906dd3d73099c70d17c1237bbe1383777f3145850c031ed23a',
        "catalogue DDL run only by the analytics view-restore migration path: it replays the ACL snapshot captured in view['acl'] and re-reads pg_default_acl afterwards, raising if the result differs; no application row is read-modify-written"),
    'apps/analytics/migration_acl.py::null_acl_defaults::execute#2': (
        '56c31144692c42906dd3d73099c70d17c1237bbe1383777f3145850c031ed23a',
        "catalogue DDL run only by the analytics view-restore migration path: it replays the ACL snapshot captured in view['acl'] and re-reads pg_default_acl afterwards, raising if the result differs; no application row is read-modify-written"),
    'apps/analytics/migration_acl.py::null_acl_defaults::execute#3': (
        '56c31144692c42906dd3d73099c70d17c1237bbe1383777f3145850c031ed23a',
        "catalogue DDL run only by the analytics view-restore migration path: it replays the ACL snapshot captured in view['acl'] and re-reads pg_default_acl afterwards, raising if the result differs; no application row is read-modify-written"),
    'apps/analytics/migration_acl.py::null_acl_defaults::execute#4': (
        '56c31144692c42906dd3d73099c70d17c1237bbe1383777f3145850c031ed23a',
        "catalogue DDL run only by the analytics view-restore migration path: it replays the ACL snapshot captured in view['acl'] and re-reads pg_default_acl afterwards, raising if the result differs; no application row is read-modify-written"),
    'apps/analytics/migration_acl.py::restore::execute#3': (
        '926d688578114158d1ce63e4b2b1c940f6ee9d541b079a0e9a26539a659b0c78',
        'catalogue GRANT/REVOKE replays the captured ACL snapshot and raises RuntimeError unless the recaptured ACL equals the expected one; deterministic and self-verifying, touches no application row'),
    'apps/analytics/migration_views.py::restore::execute#6': (
        '60e92258525c3ba0b443db12ab8e1d12f5d65c49cff09a98021802692e5bef6b',
        'CREATE VIEW / COMMENT / index DDL replaying a captured snapshot inside the restore migration; a concurrent duplicate fails loudly (relation exists) rather than writing a derived value'),
    'apps/analytics/migration_views.py::restore::execute#9': (
        '60e92258525c3ba0b443db12ab8e1d12f5d65c49cff09a98021802692e5bef6b',
        'CREATE VIEW / COMMENT / index DDL replaying a captured snapshot inside the restore migration; a concurrent duplicate fails loudly (relation exists) rather than writing a derived value'),
    'apps/analytics/models.py::PlatformAnalyticsConnection.load::get_or_create#1': (
        '6ce31a861cbb6dbb01ba3294ad9155d2d0ef122f71f686e9096bdbd1106190e8',
        'singleton get_or_create(singleton=True) keyed on the unique singleton marker, so a losing concurrent creator receives the existing row'),
    'apps/analytics/provisioning.py::_call::execute#1': (
        'a58154445b18ba7bd8ad520bbcb3a849fafbb12c792c60280e9d9119c4e6e149',
        'executes one fixed provisioning function inside its own atomic block; its only callers (analytics services _set_login/revoke_login) hold the connection row lock, and the DB functions are idempotent ensure/drop operations'),
    'apps/analytics/services.py::_set_login::save#1': (
        'e8e66323425fd65a2a53150573e25dd7e6dff49c91ee2b7039fc9b2ce0ac4f2f',
        '_row(scope, lock=True) select_for_update inside transaction.atomic; login_role existence is checked under that lock before provisioning and the save'),
    'apps/analytics/services.py::revoke_login::save#1': (
        '3be55eee68a0a82715eadc93a57d9073d7cb0be0a5a38d4b50f313d39858d8f7',
        '_row(scope, lock=True) select_for_update inside transaction.atomic before the role is dropped and the row cleared'),
    'apps/analytics/services.py::update::save#1': (
        '4f1cf6b5f705f55dfde980db49203d05223abed99443f82b283f41b006947f9b',
        'tenant_write gate plus _row(scope, lock=True) select_for_update inside transaction.atomic; every compare-and-set reads the locked row'),
    'apps/apiclients/models.py::ApiClient.issue::save#1': (
        'd41ae3e93176d436625d507050a81454dd83ba0c2b62dff4f8040709ad58272a',
        'creates a brand-new ApiClient with a freshly generated random secret; the object is invisible to every other writer until it is saved once'),
    'apps/apiclients/telemetry.py::_record_observation::execute#1': (
        '1d663ac41582f909930f5596230a77dfb66ac104a99d12252e37734585e990d8',
        'not a SQL write: execute() runs a Redis pipeline that HSETs the latest observation payload for one client_id and sets a TTL; last-writer-wins is the intended semantics and no value is derived from a previous read'),
    'apps/audit/batches.py::seal_scope::bulk_create#1': (
        'db726761856010e382369757c9ae00b95b6176823a47532997389ea64191409d',
        '_scope_lock plus select_for_update on the active AuditSigningKey inside transaction.atomic; the unbatched-row set, previous batch_seq and new batch/leaf inserts are computed under that scope lock'),
    'apps/audit/batches.py::seal_scope::create#1': (
        'db726761856010e382369757c9ae00b95b6176823a47532997389ea64191409d',
        '_scope_lock plus select_for_update on the active AuditSigningKey inside transaction.atomic; the unbatched-row set, previous batch_seq and new batch/leaf inserts are computed under that scope lock'),
    'apps/audit/keys.py::provision_audit_mac_key::create#1': (
        'c2ee00d767f0bd551da569757760840937a9a0b9cf644513ead00ea3d928c4be',
        "AuditMacKey is unique per makerspace scope; create runs in a savepoint and a concurrent creator hits IntegrityError and re-reads the winner's row"),
    'apps/audit/models_signing.py::AuditSigningKeyRotation.save::save#1': (
        '02cded42a0b82f89eac21534049d4f76d2161cf29a6db9b80dffef1dbd6d6b5c',
        'insert-only model: save refuses any existing pk (immutable), and the sole creator prepare_rotation inserts under _scope_lock and the signing-key select_for_update'),
    'apps/audit/rotation_lifecycle.py::finalize_rotation::update#1': (
        'a740109895787ed1963f5bcac2a60f01e25d5edf9d022c2ebd682fdcf78c7e31',
        '_scope_lock plus select_for_update on the active signing key inside transaction.atomic; the pending-rotation claim and batch head are re-verified under the lock before the constants are written'),
    'apps/audit/rotation_lifecycle.py::finalize_rotation::update#2': (
        'a740109895787ed1963f5bcac2a60f01e25d5edf9d022c2ebd682fdcf78c7e31',
        '_scope_lock plus select_for_update on the active signing key inside transaction.atomic; the pending-rotation claim and batch head are re-verified under the lock before the constants are written'),
    'apps/audit/rotation_lifecycle.py::prepare_rotation::create#1': (
        'f44a11b7e4a8ec3656be870735829f25dce14cd0176e55609ebbb6936289486a',
        '_scope_lock plus select_for_update on the active signing key inside transaction.atomic; a pending rotation is returned instead of creating a second one'),
    'apps/audit/rotation_lifecycle.py::prepare_rotation::create#2': (
        'f44a11b7e4a8ec3656be870735829f25dce14cd0176e55609ebbb6936289486a',
        '_scope_lock plus select_for_update on the active signing key inside transaction.atomic; a pending rotation is returned instead of creating a second one'),
    'apps/audit/signing.py::provision_signing_key::create#1': (
        'aabf6b5cf82b7beaab9c8a507e7714915c0218e135c0e4272654e84174419022',
        'one active key per scope: the create runs in a savepoint and a concurrent creator hits the active-key unique constraint, caught by IntegrityError and replaced by a re-read of the winner'),
    'apps/audit/verification_runs.py::request_run::create#1': (
        '1e186f5861dd7790da86aa8f8d18285839911646a5ae9ec3b3646f0fc81884da',
        'Makerspace row select_for_update inside transaction.atomic; the active-run check and the new AuditVerificationRun insert happen under that lock'),
    'apps/backup/artifact_ledger.py::mark_managed_bytes_deleted::update#1': (
        'f72abe2a5b68e02a74b7a505ae3931802c45b4247bc2c82052718ac450db800d',
        'the function takes select_for_update (row = BackupArtifactLedger.objects.select_for_update().get(pk=artifact_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/backup/offsite_push.py::_claim::update#1': (
        'edab4aed1d138399f6acc4817135fc40e88afec5cab28839a67411cdb2456b0e',
        'the function takes select_for_update (BackupDestinationUpload.objects.select_for_update(skip_locked=True)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/backup/promotion.py::_promote_atomic::update#1': (
        '5b72a5c30b86c0af125e8cb55ad12a505b689f3a2c37285c47f4382ca5e4ddef',
        'runs after _lock_artifacts(artifact_ids) and _lock_components(artifact) (promotion.py:50,54) locked the artifact ledger and component rows, and the archive row is locked at line 55; the UPDATE targets exactly the locked artifact components'),
    'apps/backup/services_archive_failures.py::_commit_archive_failed::update_or_create#1': (
        'ad3fdf4f5478d3a9ed59a4433babc63bae73ab16688b33b27c919b2fa3be9ff3',
        'the function takes select_for_update (archive = BackupArchive.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/backup/services_archives.py::_commit_archive_available::update_or_create#1': (
        '4ee8590a9bf1726c02ef6aca9d7224f8644c674d8898c01092e45c32fc6f9bb3',
        'the function takes select_for_update (archive = BackupArchive.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/backup/services_lease.py::_claim_lease::get_or_create#1': (
        '9f233464c6b84a0364b47186a5867eca2fc7615ccfa77e51325ca9a816fe44a7',
        'the function takes select_for_update (row, _ = BackupLease.objects.select_for_update().get_or_create() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/backup/services_runs.py::_claim_scheduled_window::create#1': (
        'e77e0dcd060e84373a8efb71218f8f26d6aad491601afd3f04bb58da534dd86e',
        'the function takes select_for_update (row = PlatformBackupSettings.objects.select_for_update().filter(pk=1).first()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/backup/station_revocation.py::revoke_station_credentials::update#1': (
        '0b3b6783cfe5619d2b1a156596a47ac6d573efcffb1c2b1382fb26ec077ab8ac',
        'the function takes select_for_update (credentials = StationCredential.objects.select_for_update()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/bookings/loan_context_services.py::mutate::create#1': (
        'a7bfb44b02f2aa5904ca9e9945c3ceff9aa24300ecb072f23d0c852bc3549b78',
        'the function takes select_for_update (spaces = {x.pk: x for x in BookableSpace.objects.select_for_update(nowait=True, of=("self") before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/bookings/loan_context_services.py::mutate::save#1': (
        'a7bfb44b02f2aa5904ca9e9945c3ceff9aa24300ecb072f23d0c852bc3549b78',
        'the function takes select_for_update (spaces = {x.pk: x for x in BookableSpace.objects.select_for_update(nowait=True, of=("self") before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/bookings/organization_hours_admin.py::update_allowance::save#1': (
        '3fef1e3c7743256eb36969ffe458f2143538bfe10ee821b90cd79a03d2da23a7',
        'the function takes select_for_update (row = OrganizationHoursAllowance.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/bookings/reminders.py::_upgrade_pending_legacy::get_or_create#1': (
        '30545a4630c55fc0350c6e3a8591e0c8cfb187320c4c0284f8449dda4dc15667',
        'the function takes select_for_update (pending = schedules.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/bookings/services_gallery.py::reorder_photos::save#1': (
        '5e69c2eb826e11aecfc2d55c4a6828f75260fa5dd4f9cb4a04fea252c8b0033d',
        'the function takes select_for_update (rows = {row.pk: row for row in BookableSpacePhoto.objects.select_for_update().filter(space) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/bookings/services_spaces.py::create_space::save#1': (
        '14381cb425240e134c9866b5e3b7df507a3a67f3904edce0016147bfeabbc219',
        'the function takes select_for_update (locked_makerspace = Makerspace.objects.select_for_update().get(pk=makerspace.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/bookings/views_feed.py::BookingFeedSettingsView.post::get_or_create#1': (
        '0ed065a8b2ffbf9ee6009837c0378ed9a92422ea02f113e4d82362ac7c5636da',
        'the function takes select_for_update (owner = type(request.user).objects.select_for_update().get(pk=request.user.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/boxes/api_views_external.py::_create_asset::create#1': (
        '5023e59c313972e890b1774cb49b7a5d0ecb50a57c50294c689884f8b2e06d07',
        'product fetched select_for_update; asset insert runs in a savepoint and the asset_tag unique constraint turns a concurrent duplicate into IntegrityError mapped to a validation error'),
    'apps/boxes/api_views_qr.py::CreateBoxQrView.post::create#1': (
        'bb98fb293a89f1808f2646bbf18efece6039d9025482da08bcdabc02a45edbda',
        '@transaction.atomic with require_module_locked (makerspace row lock); the box label is guarded by uniq_box_label_per_makerspace and the QrCode row is created for the box created in this request'),
    'apps/boxes/api_views_qr.py::CreateBoxQrView.post::save#1': (
        'bb98fb293a89f1808f2646bbf18efece6039d9025482da08bcdabc02a45edbda',
        '@transaction.atomic with require_module_locked (makerspace row lock); the box label is guarded by uniq_box_label_per_makerspace and the QrCode row is created for the box created in this request'),
    # 1290 sweep: re-pin QR creation; reviewed guard still holds at apps/boxes/models.py:170 (partial unique constraint for the active target)
    'apps/boxes/api_views_qr.py::CreateToolQrView.post::get_or_create#1': (
        '3f15a857f73bd7c62c9afb35410e2d2601930924eeee0ffcae0d1885091042c5',
        'The atomic view locks the makerspace and the selected asset or product at apps/boxes/api_views_qr.py:110, apps/boxes/api_views_qr.py:113 and apps/boxes/api_views_qr.py:118. The active-only get_or_create is backed by uniq_active_qr_per_target (apps/boxes/models.py:170)'),
    'apps/boxes/asset_rebind.py::_resolve_destination_product::create#1': (
        '95af922af6de6dd424f2214a4862b57a2d67b0b3814217570a45ad98acecaeed',
        'only called from move_asset_across_makerspaces, which holds require_module_locked on the destination makerspace (row lock) and select_for_update on the candidate products, so the find-or-create of the destination product is serialised per destination'),
    'apps/boxes/asset_rebind.py::move_asset_across_makerspaces::create#1': (
        '6f269e10c21a108afe4ad859897f3a4a007c89216b59106486254f21aeedbe8a',
        'asset and candidate products fetched select_for_update and the destination makerspace is row-locked through require_module_locked; the unique asset_tag per makerspace turns a late duplicate into IntegrityError'),
    'apps/boxes/asset_rebind.py::move_asset_across_makerspaces::save#1': (
        '6f269e10c21a108afe4ad859897f3a4a007c89216b59106486254f21aeedbe8a',
        'asset and candidate products fetched select_for_update and the destination makerspace is row-locked through require_module_locked; the unique asset_tag per makerspace turns a late duplicate into IntegrityError'),
    'apps/boxes/external_qr.py::assign_external_qr::create#1': (
        'e39805f35e2032281779d67f392f9fb5969acb026e34c946458237e1d39f0939',
        'QrCode insert runs in a savepoint backed by uniq_external_qr_value_per_makerspace and uniq_active_qr_per_target; IntegrityError is mapped to a conflict after re-reading the holder'),
    'apps/boxes/rebind.py::rebind_qr_target::create#1': (
        '6370f4c846a00ec75a3e6fa0d6e4c8b87bc38670d4480af439c174a5449f77fe',
        'QR fetched via locked_qr_for_action (select_for_update) and target via _locked_target; the save runs in a savepoint with uniq_active_qr_per_target mapped from IntegrityError to a conflict'),
    'apps/boxes/rebind.py::rebind_qr_target::save#1': (
        '6370f4c846a00ec75a3e6fa0d6e4c8b87bc38670d4480af439c174a5449f77fe',
        'QR fetched via locked_qr_for_action (select_for_update) and target via _locked_target; the save runs in a savepoint with uniq_active_qr_per_target mapped from IntegrityError to a conflict'),
    'apps/boxes/serializers.py::CreateBoxQrSerializer.create::create#1': (
        'c989488888ee2f1f149611d107b6a4841041f0c40caec67b8b734de42920cbc0',
        'Box insert runs in a savepoint; uniq_box_label_per_makerspace raises IntegrityError mapped to a validation error, so duplicates cannot both commit'),
    'apps/card_designs/approval.py::set_level::update_or_create#1': (
        'e78ff0a4859a749c581496a04cce260ee813c1cb4fa3673ed8c72267ea2f666b',
        'CardApprovalSetting.update_or_create (Django wraps it in atomic with select_for_update) sets the single constant bool required for one scope key; no value is derived from an earlier read'),
    'apps/card_designs/cutouts.py::_fail::save#1': (
        'f74a3d652093bf1907e6cdee7ab1f3077a3382a0f31190c5ccd1e3c44879843c',
        '@transaction.atomic and the row is re-read with _live(pk, locked=True) (select_for_update) before state/error constants are written'),
    'apps/card_designs/cutouts.py::_fail::update#1': (
        'f74a3d652093bf1907e6cdee7ab1f3077a3382a0f31190c5ccd1e3c44879843c',
        '@transaction.atomic and the row is re-read with _live(pk, locked=True) (select_for_update) before state/error constants are written'),
    'apps/card_designs/cutouts.py::request::create#1': (
        '2766d586c040194c3311c7896d41cb8032c4f1eae0afed71dc6b8349f053be9a',
        '@transaction.atomic; the card row is taken select_for_update ("one request per card at a time") and the quota check is the locked variant before the CardPhotoCutout insert'),
    'apps/card_designs/cutouts.py::run::save#1': (
        '40ccd5f9277614179842731b77cc2bcdbedef0e2756c58325e292a4a4e73a57a',
        'the claim goes through _claim and the completion block re-reads the cutout with _live(pk, locked=True) inside transaction.atomic, discarding the result if the source_key changed'),
    'apps/card_designs/cutouts.py::set_use::save#1': (
        '50d5cee269f6d54254b98966da08a5a7db70831c24e71c0409899d9eedeed3d5',
        'save(update_fields) writes only the use_cutout boolean (a constant from the request) and updated_at; last-writer-wins on a display preference with no read-derived value'),
    'apps/card_designs/designs.py::_publish::save#1': (
        '7f8c4698264f4bbbdd9f294071d4b7ecaa41b683bb137ab4f102b19daa1aa78a',
        'only called from publish() and decide(), both @transaction.atomic and both fetch the CardDesign with select_for_update before calling it'),
}

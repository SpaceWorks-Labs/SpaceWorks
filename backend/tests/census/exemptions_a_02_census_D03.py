"""D03 per-site review, lane A (apps a-l), decision 827: exact key -> (AST fingerprint, site-specific reason)."""
EXEMPTIONS = {
    'apps/accounts/services_registration.py::register_member::save#1': (
        'db064ba4271ee6a8cfd442c833c90eff8337eef05e81cae4f58516b86d9d98fb',
        'existing user fetched select_for_update inside transaction.atomic; the new-user insert runs in a savepoint and an IntegrityError (unique email/username) falls back to re-fetching the winner under select_for_update'),
    'apps/accounts/services_social_identity.py::_explicit_link::create#1': (
        '4b49433ca04d449ce1b5a98d4ac0eb97dce4ca7ae88d24a864912624d0214082',
        'User and the (user, provider) SocialIdentity row are select_for_update; the create is guarded by the SocialIdentity unique constraint with IntegrityError mapped to identity_conflict'),
    'apps/accounts/services_social_identity.py::resolve_social_identity::create#1': (
        'e2fa6237c0f44a0cb78f55766d6bf36dd4c039d2c5a181c575cfca14e76ddf10',
        'runs in transaction.atomic with SocialIdentity and matched User fetched select_for_update; creates are guarded by the unique (provider, provider_sub) key with IntegrityError handling'),
    'apps/accounts/services_social_identity.py::resolve_social_identity::save#1': (
        'e2fa6237c0f44a0cb78f55766d6bf36dd4c039d2c5a181c575cfca14e76ddf10',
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
    'apps/accounts/services_tokens.py::revoke_device_grant::update#1': (
        '4621147c066a66ea393129fdba8ede961f1bc0608de213241218bb932cb24fdd',
        '@transaction.atomic with the User taken select_for_update(no_key) first; grant/push updates set constants (REVOKED, inactive) so they are idempotent'),
    'apps/accounts/staff_account_lifecycle.py::_revoke_row::save#1': (
        '16d69dee83669647b4bd8466b47ec372d6a790cf7b48c85d14564a4052f2e6cc',
        'writes the constants status=revoked, revoked_at, revoked_by; both callers hold a lock (revoke: scoped_space and target_row lock=True under staff_write; disable: lock_credentials on the user) and a second run just re-sets revoked'),
    'apps/accounts/staff_account_lifecycle.py::restore::save#1': (
        '8396fcf1ad2377263e6f012b69d459ab8950dfeadd3760ef57eccef125d0a1b5',
        'staff_write plus scoped_space(lock=True) and target_row(lock=True); status is checked under the lock before the write'),
    'apps/accounts/staff_invitation_acceptance.py::_challenge::create#1': (
        '4872a5e0663bf844592380408326f919ea5cf448c5efcf10977a59a95f136d51',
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
        'deb859f319e5b1bf6abce6d2035bfdeedaa19359b9624b1608a29b0491f122f2',
        'each insert runs in its own savepoint and relies on the unique username constraint; a concurrent collision raises IntegrityError and a new random candidate is tried'),
    'apps/accounts/views_self_service.py::AccountProfileView.patch::save#1': (
        '09cc20af4826f78d24641c5cab92c4e037d9ce0768ac14e50411bb97be5ec335',
        'User fetched select_for_update inside transaction.atomic after the feature gate lock; the partial serializer update is applied to that locked row'),
    'apps/accounts/web_sessions.py::revoke_legacy_session::get_or_create#1': (
        'a7b48f73f04581fc2df460472a2414caeb7d43ad04be574dd728ee9ce0240793',
        '@transaction.atomic; User select_for_update(no_key) and OutstandingToken select_for_update first; BlacklistedToken.get_or_create is unique on token'),
    'apps/accounts/web_sessions.py::revoke_session::get_or_create#1': (
        '31b972ab910f38925c1a2daa514d31b7247722a474eb18542baa2d30890964f4',
        '@transaction.atomic; User select_for_update(no_key) and OutstandingToken select_for_update first; BlacklistedToken.get_or_create is unique on token'),
    'apps/admin_api/bulk_import_members_apply.py::apply_members::save#1': (
        'b027ab726ab508b770bbe6b85bf28d4c58d669c6b13d8cb9d74b40cc6ac941bd',
        'row is an ImportedMember built and first saved inside this transaction.atomic (bulk_import_members_apply.py:75-79) so no other writer can see it before commit; the tenant is locked by require_membership_feature_locked at line 58; the quoted lock at line 90 belongs to the update branch only'),
    'apps/admin_api/bulk_import_members_apply.py::apply_members::save#2': (
        'b027ab726ab508b770bbe6b85bf28d4c58d669c6b13d8cb9d74b40cc6ac941bd',
        'row is an ImportedMember built and first saved inside this transaction.atomic (bulk_import_members_apply.py:75-82) so no other writer can see it before commit; the tenant is locked by require_membership_feature_locked at line 58; the quoted lock at line 90 belongs to the update branch only'),
    'apps/admin_api/cloud_work.py::chunk::update#1': (
        'ff9029661ff3ca2b8aed0aabf77078dd7d249dd953fc7e12a6a4396f5374008b',
        'single conditional UPDATE ... WHERE pk=job.pk AND status=job.status (cloud_work.py:31) is a database-side compare-and-set that matches nothing if another worker already moved the job, and it writes only constants; the quoted lock at line 52 is on a later path'),
    'apps/admin_api/services_staff.py::attach_staff_membership::create#1': (
        '2baf9222847d1a1c542b3be084e935d739a28cb38138f04e639c43502eb49a10',
        'Inside atomic after lock_makerspace(write); the membership belongs to an account inserted in this same transaction, so no other writer can hold a row for it'),
    'apps/admin_api/views_makerspace_profile.py::MakerspaceProfileView._locked_rows::get_or_create#1': (
        '801e3589b159a42a390825797265a631256dd14a8c4cc0b9890f8627d2a6d154',
        'MakerspacePaymentSettings.makerspace is a OneToOneField (payments/models_settings.py:34) so concurrent creators converge on one row; lines 68-72 re-check exists() after a validation error; the root locks come after the insert on purpose (comments at lines 55-63) to keep the settings-first lock order'),
    'apps/admin_api/views_makerspaces.py::MakerspaceDetailView.perform_update::save#1': (
        'f391566cf601781b5bf34ae09bc28acd4d03fcde76dc40387111be99e5c1fa42',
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
        'b811faa69dc309f434ecf0434666f3f18de7edadd6385d1339cc0f7b147a28f3',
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
        'e1e694fc29c4706a6db30a9bb9bd8ec8aac8c234ad9cd2db2c0e6a6537800fa2',
        '_row(scope, lock=True) select_for_update inside transaction.atomic; login_role existence is checked under that lock before provisioning and the save'),
    'apps/analytics/services.py::revoke_login::save#1': (
        '3be55eee68a0a82715eadc93a57d9073d7cb0be0a5a38d4b50f313d39858d8f7',
        '_row(scope, lock=True) select_for_update inside transaction.atomic before the role is dropped and the row cleared'),
    'apps/analytics/services.py::update::save#1': (
        '63c923ab1f4391ec31505d24e39dcfa3b7621852e5882d5cf3688048c6483dc2',
        'tenant_write gate plus _row(scope, lock=True) select_for_update inside transaction.atomic; every compare-and-set reads the locked row'),
    'apps/apiclients/models.py::ApiClient.issue::save#1': (
        'd41ae3e93176d436625d507050a81454dd83ba0c2b62dff4f8040709ad58272a',
        'creates a brand-new ApiClient with a freshly generated random secret; the object is invisible to every other writer until it is saved once'),
    'apps/apiclients/telemetry.py::_record_observation::execute#1': (
        '1d663ac41582f909930f5596230a77dfb66ac104a99d12252e37734585e990d8',
        'not a SQL write: execute() runs a Redis pipeline that HSETs the latest observation payload for one client_id and sets a TTL; last-writer-wins is the intended semantics and no value is derived from a previous read'),
    'apps/audit/batches.py::seal_scope::bulk_create#1': (
        'a406432a25aa3e8431137984638f1cb20f5f775c5652c1f1dbec8be3f6c8f7e5',
        '_scope_lock plus select_for_update on the active AuditSigningKey inside transaction.atomic; the unbatched-row set, previous batch_seq and new batch/leaf inserts are computed under that scope lock'),
    'apps/audit/batches.py::seal_scope::create#1': (
        'a406432a25aa3e8431137984638f1cb20f5f775c5652c1f1dbec8be3f6c8f7e5',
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
        '3e1ada9810e618be784e4d1a8a1c69efd06421a5ba589a539b7ed789bb4b9e19',
        'Makerspace row select_for_update inside transaction.atomic; the active-run check and the new AuditVerificationRun insert happen under that lock'),
    'apps/backup/artifact_ledger.py::mark_managed_bytes_deleted::update#1': (
        '92da6ba21e0ee7e2d4c1285be648ce10df1c0ff4edade58d5b7071a18236de42',
        'the function takes select_for_update (row = BackupArtifactLedger.objects.select_for_update().get(pk=artifact_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/backup/offsite_push.py::_claim::update#1': (
        'edab4aed1d138399f6acc4817135fc40e88afec5cab28839a67411cdb2456b0e',
        'the function takes select_for_update (BackupDestinationUpload.objects.select_for_update(skip_locked=True)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/backup/promotion.py::_promote_atomic::update#1': (
        '4b13b93062b090cccc95b69c538e29e013ce163760a2d7364abaf021b02a9ff7',
        'runs after _lock_artifacts(artifact_ids) and _lock_components(artifact) (promotion.py:50,54) locked the artifact ledger and component rows, and the archive row is locked at line 55; the UPDATE targets exactly the locked artifact components'),
    'apps/backup/services_archive_failures.py::_commit_archive_failed::update_or_create#1': (
        '6bdeb09031664088fa0fa83f380789db3c51b5b6929b570b3c04756f3f956630',
        'the function takes select_for_update (archive = BackupArchive.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/backup/services_archives.py::_commit_archive_available::update_or_create#1': (
        'c3c75c9cca74d0ec4e58ba18cb9194552fad23399b73682a07b6eaf9b64d0403',
        'the function takes select_for_update (archive = BackupArchive.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/backup/services_lease.py::_claim_lease::get_or_create#1': (
        '9f233464c6b84a0364b47186a5867eca2fc7615ccfa77e51325ca9a816fe44a7',
        'the function takes select_for_update (row, _ = BackupLease.objects.select_for_update().get_or_create() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/backup/services_runs.py::_claim_scheduled_window::create#1': (
        'f2755a0b53cd675bb8b6aa072801e03413ea3e1d80d827aff949feba9c2f161f',
        'the function takes select_for_update (row = PlatformBackupSettings.objects.select_for_update().filter(pk=1).first()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/backup/station_revocation.py::revoke_station_credentials::update#1': (
        'b02a1bdb9ed952ff5d8c0d6c7b7386732eda3c8c090c909070d7f9321fbe8009',
        'the function takes select_for_update (credentials = StationCredential.objects.select_for_update()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/bookings/loan_context_services.py::mutate::create#1': (
        '536f39482ef390b72a008d34aefe52787b8cb2f19025564660c2d8c2b754cf50',
        'the function takes select_for_update (spaces = {x.pk: x for x in BookableSpace.objects.select_for_update(nowait=True, of=("self") before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/bookings/loan_context_services.py::mutate::save#1': (
        '536f39482ef390b72a008d34aefe52787b8cb2f19025564660c2d8c2b754cf50',
        'the function takes select_for_update (spaces = {x.pk: x for x in BookableSpace.objects.select_for_update(nowait=True, of=("self") before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/bookings/organization_hours_admin.py::update_allowance::save#1': (
        'c0e42181e5796609f2665baf616e57a1f2e5d6fecdc7a08e41f3e6f86396bd06',
        'the function takes select_for_update (row = OrganizationHoursAllowance.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/bookings/reminders.py::_upgrade_pending_legacy::get_or_create#1': (
        '3882756cf10c76bde26297ba9e659b4974862b0188cf68319e646de05a20e958',
        'the function takes select_for_update (pending = schedules.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/bookings/services_gallery.py::reorder_photos::save#1': (
        '5e69c2eb826e11aecfc2d55c4a6828f75260fa5dd4f9cb4a04fea252c8b0033d',
        'the function takes select_for_update (rows = {row.pk: row for row in BookableSpacePhoto.objects.select_for_update().filter(space) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/bookings/services_spaces.py::create_space::save#1': (
        '1d4ae2493d59c27755cacb8e3d92f932baf4d212c784c67e194755f533b75194',
        'the function takes select_for_update (locked_makerspace = Makerspace.objects.select_for_update().get(pk=makerspace.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/bookings/views_feed.py::BookingFeedSettingsView.post::get_or_create#1': (
        '22ddcb00e323ac6dcae8e3652c6a485e1bc57d030de49236f0ab1f819742a345',
        'the function takes select_for_update (owner = type(request.user).objects.select_for_update().get(pk=request.user.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/boxes/api_views_external.py::_create_asset::create#1': (
        '5023e59c313972e890b1774cb49b7a5d0ecb50a57c50294c689884f8b2e06d07',
        'product fetched select_for_update; asset insert runs in a savepoint and the asset_tag unique constraint turns a concurrent duplicate into IntegrityError mapped to a validation error'),
    'apps/boxes/api_views_qr.py::CreateBoxQrView.post::create#1': (
        'd779037edb1b8182de8f52acfb3bfded8485fa84c54f5e517e7313de7ba2dda4',
        '@transaction.atomic with require_module_locked (makerspace row lock); the box label is guarded by uniq_box_label_per_makerspace and the QrCode row is created for the box created in this request'),
    'apps/boxes/api_views_qr.py::CreateBoxQrView.post::save#1': (
        'd779037edb1b8182de8f52acfb3bfded8485fa84c54f5e517e7313de7ba2dda4',
        '@transaction.atomic with require_module_locked (makerspace row lock); the box label is guarded by uniq_box_label_per_makerspace and the QrCode row is created for the box created in this request'),
    # 1290 sweep: re-pin QR creation; reviewed guard still holds at apps/boxes/models.py:170 (partial unique constraint for the active target)
    'apps/boxes/api_views_qr.py::CreateToolQrView.post::get_or_create#1': (
        'dfd2c1583c26b6370a23c2cb8324cdd701d86c7b8f61b7e74ddd90b6f67b2dd4',
        'The atomic view locks the makerspace and the selected asset or product at apps/boxes/api_views_qr.py:110, apps/boxes/api_views_qr.py:113 and apps/boxes/api_views_qr.py:118. The active-only get_or_create is backed by uniq_active_qr_per_target (apps/boxes/models.py:170)'),
    'apps/boxes/asset_rebind.py::_resolve_destination_product::create#1': (
        '95af922af6de6dd424f2214a4862b57a2d67b0b3814217570a45ad98acecaeed',
        'only called from move_asset_across_makerspaces, which holds require_module_locked on the destination makerspace (row lock) and select_for_update on the candidate products, so the find-or-create of the destination product is serialised per destination'),
    'apps/boxes/asset_rebind.py::move_asset_across_makerspaces::create#1': (
        '6e7bdf60c3e71ba0dcb635184434beff98a860701d764b6fe1516e5ffdd26599',
        'asset and candidate products fetched select_for_update and the destination makerspace is row-locked through require_module_locked; the unique asset_tag per makerspace turns a late duplicate into IntegrityError'),
    'apps/boxes/asset_rebind.py::move_asset_across_makerspaces::save#1': (
        '6e7bdf60c3e71ba0dcb635184434beff98a860701d764b6fe1516e5ffdd26599',
        'asset and candidate products fetched select_for_update and the destination makerspace is row-locked through require_module_locked; the unique asset_tag per makerspace turns a late duplicate into IntegrityError'),
    'apps/boxes/external_qr.py::assign_external_qr::create#1': (
        '2d8a5e6953fd1bea630dd04f04d0bf308284390f127498cc7a800dd838387b2f',
        'QrCode insert runs in a savepoint backed by uniq_external_qr_value_per_makerspace and uniq_active_qr_per_target; IntegrityError is mapped to a conflict after re-reading the holder'),
    'apps/boxes/rebind.py::rebind_qr_target::create#1': (
        '21cd18b38fafb31b13034b79bf6d2aeb9ae104634d3516315f8c273b7f0c9cb5',
        'QR fetched via locked_qr_for_action (select_for_update) and target via _locked_target; the save runs in a savepoint with uniq_active_qr_per_target mapped from IntegrityError to a conflict'),
    'apps/boxes/rebind.py::rebind_qr_target::save#1': (
        '21cd18b38fafb31b13034b79bf6d2aeb9ae104634d3516315f8c273b7f0c9cb5',
        'QR fetched via locked_qr_for_action (select_for_update) and target via _locked_target; the save runs in a savepoint with uniq_active_qr_per_target mapped from IntegrityError to a conflict'),
    'apps/boxes/serializers.py::CreateBoxQrSerializer.create::create#1': (
        'c989488888ee2f1f149611d107b6a4841041f0c40caec67b8b734de42920cbc0',
        'Box insert runs in a savepoint; uniq_box_label_per_makerspace raises IntegrityError mapped to a validation error, so duplicates cannot both commit'),
    'apps/card_designs/approval.py::set_level::update_or_create#1': (
        '1b1856969a52df2cfe691c8e8af4014045d5ac2833ea84f775d31e3dd020d9d4',
        'CardApprovalSetting.update_or_create (Django wraps it in atomic with select_for_update) sets the single constant bool required for one scope key; no value is derived from an earlier read'),
    'apps/card_designs/cutouts.py::_fail::save#1': (
        'b8acd5a90b1f900df14c89ede68efac64aa64e2c86945941dbe7bf5cec61e38a',
        '@transaction.atomic and the row is re-read with _live(pk, locked=True) (select_for_update) before state/error constants are written'),
    'apps/card_designs/cutouts.py::_fail::update#1': (
        'b8acd5a90b1f900df14c89ede68efac64aa64e2c86945941dbe7bf5cec61e38a',
        '@transaction.atomic and the row is re-read with _live(pk, locked=True) (select_for_update) before state/error constants are written'),
    'apps/card_designs/cutouts.py::request::create#1': (
        '2769946860a64331bd6ddcea7dfa42d1d931d9899e83a282d69eed817f28650e',
        '@transaction.atomic; the card row is taken select_for_update ("one request per card at a time") and the quota check is the locked variant before the CardPhotoCutout insert'),
    'apps/card_designs/cutouts.py::run::save#1': (
        'ef93e5e46623d23cd782797030ef334b5497317e31c8c0f5067ae4ca31d29674',
        'the claim goes through _claim and the completion block re-reads the cutout with _live(pk, locked=True) inside transaction.atomic, discarding the result if the source_key changed'),
    'apps/card_designs/cutouts.py::set_use::save#1': (
        '74c07695cf7b36d343d15edacd82f7aa1c3c72be12781927e015a470f1d536b9',
        'save(update_fields) writes only the use_cutout boolean (a constant from the request) and updated_at; last-writer-wins on a display preference with no read-derived value'),
    'apps/card_designs/designs.py::_publish::save#1': (
        '73334d0514cc75e4b41ac878da9fae5901ef53e798ebab8edabf4476c1a52c18',
        'only called from publish() and decide(), both @transaction.atomic and both fetch the CardDesign with select_for_update before calling it'),
}

"""D03 per-site review, lane A (apps a-l), decision 827: exact key -> (AST fingerprint, site-specific reason)."""
EXEMPTIONS = {
    'apps/admin_api/api_client_views.py::ApiClientDetailView.perform_update::save#1': (
        '3c5fd8cba1ec162b48adc3044eeffe36694a8cf2e3d9dc79c513a2f6327ab565',
        'FIX-840: every PATCH now re-reads the row with ApiClient.objects.select_for_update().get(pk=...) inside the atomic block before serializer.save(), so a stale instance never overwrites a concurrent revoke or rename'),
    'apps/card_designs/font_fetch.py::request_family::update#1': (
        '0a2beb345cffe52c05db6dd8cdd642c88de89e6c9d65845545cc99448f2cccd8',
        'FIX-840: the UPDATE is filtered state=FAILED (compare-and-set in the database) and only a caller whose update matched queues the weight, so a row a concurrent fetch moved to PENDING or READY is never overwritten'),
    # 1290 sweep: translated box assignment errors; reviewed guard still holds at apps/hardware_requests/handover_workflow.py:39 (makerspace row lock)
    'apps/hardware_requests/handover_workflow.py::assign_box::create#1': ('582d7d641f9db8e41b5f03e5076e0491914568f552b9fe3e3af6b2d4a6e80022', 'The makerspace and request locks serialize the box assignment and its append-only scan.'),
    'apps/hardware_requests/notification_loan_lifecycle.py::notify::save#1': (
        'a92b04cb59f0ba9f3a4a1bbbf84ae43122368a36c322060e77623adbdbdf2b68',
        'the function takes select_for_update (row = rbac.scope_notification_policy(HardwareRequest.objects.select_for_update(),) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    # 1290 sweep: added account-only renewal scoping; reviewed guard still holds at apps/hardware_requests/renewal_workflow.py:117 (tenant-scoped loan row lock)
    'apps/hardware_requests/renewal_workflow.py::renew_loan::save#1': (
        '6533f94d61e477d2c74496aa5af6e9d96b0a264a9fdd6b42d134cc9a66a8ae68',
        'Renewal locks the scoped loan FOR UPDATE in the locked makerspace. Member scope requires the exact requester and staff scope is checked for the loan source before eligibility is rechecked and the renewal count and due date are saved (apps/hardware_requests/renewal_workflow.py:117)'),
    'apps/hardware_requests/replay_prepare.py::prepare::create#1': (
        '3ec09b57b5727367332226e221d850532c9fe7e36cd39b22c31a56a39ea7300d',
        'the function takes select_for_update (existing = ReplayCommand.objects.select_for_update().filter(**owner).first()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/hardware_requests/self_checkout_helpers.py::_checkout_box::update#1': ('8e7a76d89b9d9d24b7bc6c2a2fa3d34bd1201a15503e12bc575bfa62dc7fc38e', 'Checkout locks the tenant, box and selected assets before issuing stock and setting the scoped units to issued.'),
    # 1290 sweep: translated return validation errors; reviewed guard still holds at apps/hardware_requests/self_checkout_returns.py:56 (makerspace row lock)
    'apps/hardware_requests/self_checkout_returns.py::return_tool::create#1': ('c234dfdd57491fc578325773f54064ffb82678c91bfba6d8d15fcb1c02a8b6d8', 'The locked makerspace servability check, active QR loan and single-use evidence checks precede the return event.'),
    # 1290 sweep: translated return validation errors; reviewed guard still holds at apps/hardware_requests/self_checkout_returns.py:56 (makerspace row lock)
    'apps/hardware_requests/self_checkout_returns.py::return_tool::create#2': ('c234dfdd57491fc578325773f54064ffb82678c91bfba6d8d15fcb1c02a8b6d8', 'The append-only return scan uses the locked QR and owned loan in the transaction that records the return.'),
    # 1290 sweep: translated return validation errors; reviewed guard still holds at apps/hardware_requests/self_checkout_returns.py:56 (makerspace row lock)
    'apps/hardware_requests/self_checkout_returns.py::return_tool::create#3': ('c234dfdd57491fc578325773f54064ffb82678c91bfba6d8d15fcb1c02a8b6d8', 'The report is inserted in the same locked loan transaction as its inventory hold and return evidence.'),
    'apps/hardware_requests/waitlist.py::join::create#1': (
        '2b02164adeec7d110bc2583c498469ab5139b2aaceb8999be99b1476bfee38c8',
        'the function takes select_for_update (product = type(product).objects.select_for_update().get(pk=product.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/hosting_requests/retention.py::_redact_batch::update#1': (
        '2ebf54e5f4e3537cb846be43e221049cff912af09d56eef064a48fee8c8a0799',
        'rows chosen by _locked_ids with select_for_update(skip_locked=True) inside transaction.atomic; the redaction writes constants (REDACTED_VALUES, now) so a repeat is a no-op'),
    'apps/hosting_requests/workflow.py::accept::save#1': (
        '375176dfcddaf6f1836aaaf1fb2ea65a529f66d92fcf69499dc503fc439a7f1c',
        '@transaction.atomic and the row comes from _locked (select_for_update); _transition validates the state machine on the locked row'),
    'apps/hosting_requests/workflow.py::cancel_invitation::save#1': (
        '0c656e3878ecc190b3d163f76e95df9f6910b7c299197e340ac36b934e6f91d2',
        '@transaction.atomic and the row comes from _locked (select_for_update) with the scope re-checked after the lock'),
    'apps/hosting_requests/workflow.py::create_invitation::save#1': (
        '497c47929951ea7e312d29ad059e2cb2d2019083d82840b01986cb0eb913871b',
        'inserts a brand-new HostingRequest row inside transaction.atomic with a freshly minted token digest; no existing row is read-modified'),
    'apps/hosting_requests/workflow.py::open_by_token::save#1': (
        'dbd0de7008140648a279d4854865bcbec28a694a27cffce9dc873a4ff132a684',
        '@transaction.atomic and the row comes from _locked (select_for_update); the PENDING_VERIFICATION check precedes the transition under the lock'),
    'apps/hosting_requests/workflow.py::reject::save#1': (
        '91d340233ec86eaec12606f465980d8cd67ba457ae7a33816a98b36bc2b59e5e',
        '@transaction.atomic and the row comes from _locked (select_for_update); created_makerspace is checked on the locked row'),
    'apps/hosting_requests/workflow.py::request_changes::save#1': (
        '83a8ed6b8a5b4a93d0a17e2d04745d0c2c2a00872c3a3a1ddd1f38b830dbb028',
        '@transaction.atomic and the row comes from _locked (select_for_update) before the state change and token rotation'),
    'apps/hosting_requests/workflow.py::resubmit::save#1': (
        '3be48a4f2e93d614e5c474651b27e345c0401f19d3add45ac67c2465b3e11f1f',
        '@transaction.atomic and the row comes from _locked (select_for_update); status must still be CHANGES_REQUESTED under the lock'),
    # 1290 sweep: re-pin ID programme card insertion; reviewed guard still holds at apps/id_programmes/models.py:128 (partial unique constraint for programme and user)
    'apps/id_programmes/cards.py::add::create#1': (
        'b2a7d558cb1ec81fddb3fb6d4a0d7de219e04883b379dd4b913cf746c6123513',
        'The atomic insert checks programme email and user duplicates. The partial unique constraints reject a concurrent duplicate for a nonempty email digest at apps/id_programmes/models.py:124 or a non-null user (apps/id_programmes/models.py:128)'),
    'apps/id_programmes/cards.py::decide::save#1': (
        '0a1a23c24ee482bb026522a78161e4a9db3aa6300cfcf9514b26a6e3f464c398',
        '@transaction.atomic; IdProgramme and the selected IdProgrammeCard rows are taken select_for_update before _apply/assign/save'),
    'apps/id_programmes/cards.py::edit::save#1': (
        '98b9f330189926179d74df1dba96f8167055b2aa903d688b2e566e6bff6f370d',
        'save(update_fields) writes only the name/answers values supplied in the request (no value derived from an earlier read), so interleaved edits are last-writer-wins on those fields by design'),
    'apps/id_programmes/numbering.py::assign::save#1': (
        '17a183861d146afbab9736eecf4304ada20cb0ae300b3e7c1190933316aec9d3',
        'docstring contract: caller holds the programme row lock; its only caller decide() takes IdProgramme select_for_update first, so next_sequence is read and written under that lock'),
    'apps/id_programmes/services.py::create::get_or_create#1': (
        '9e341635ab02bfed30a12b473d139036d978cbc91546cb6bc7a309dd290d60c3',
        '@transaction.atomic; inserts a new IdProgramme whose slug is guarded by uniq_id_programme_slug, and the card design is found-or-created through resolution.get_or_create (savepoint plus IntegrityError fallback)'),
    'apps/id_programmes/views.py::OrganizationProgrammeListView.post::create#1': (
        'da2ca3c78242443aa07880dc02a2bc197a35ca6f756c01826c5aad7cae06ea34',
        'false positive for a write: .create is the call to services.create (itself @transaction.atomic and guarded by uniq_id_programme_slug), no model row is touched in the view'),
    'apps/id_programmes/views.py::ProgrammeDesignView.get::get_or_create#1': (
        '0c9c088903046cee6eff9f27f9f73be1e015d17885c45f13f713c384d7b3412d',
        "get_or_create is card_designs.resolution.get_or_create: the insert runs in a savepoint and a concurrent creator's IntegrityError re-reads the existing design row"),
    'apps/integrations/broadcasts_delivery.py::retry::save#1': (
        '171083266ebba193a1c74a92a3f97e5360c1d0777d6dfba3523ec6dc9170a87f',
        'the function takes select_for_update (makerspace = Makerspace.objects.select_for_update().get(pk=log.makerspace_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/broadcasts_worker.py::broadcast_batch::get_or_create#1': (
        '9dbd9778898c4dd1b4666bf831fd7f5681163096ff18bab62b65773b6e71b7ee',
        'the function takes select_for_update (makerspace = Makerspace.objects.select_for_update().get(pk=candidate.makerspace_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/broadcasts_worker.py::broadcast_batch::save#1': (
        '9dbd9778898c4dd1b4666bf831fd7f5681163096ff18bab62b65773b6e71b7ee',
        'the function takes select_for_update (makerspace = Makerspace.objects.select_for_update().get(pk=candidate.makerspace_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/dispatch_outbox.py::_reserve_email::create#1': (
        'd7b0f4b0decf463551053b12a65ac60c4bd12a4d5b7e05f7b337e674b54eb5a7',
        'the function takes select_for_update (makerspace = type(makerspace).objects.select_for_update(no_key=True).get(pk=makerspace.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/dispatch_outbox.py::_reserve_email::save#1': (
        'd7b0f4b0decf463551053b12a65ac60c4bd12a4d5b7e05f7b337e674b54eb5a7',
        'the function takes select_for_update (makerspace = type(makerspace).objects.select_for_update(no_key=True).get(pk=makerspace.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/document_email_state.py::decide::get_or_create#1': (
        '8366cb1e8bdb865e040b707a3ca99d45c223425b1771ed0f1b777be1164ad10e',
        'DocumentEmailIntent has UniqueConstraint(makerspace, document, recipient, intent_key) (integrations/models_document_email.py:22) so concurrent creators converge; the row is locked select_for_update at line 82 before any state transition, all inside tenant_write plus transaction.atomic'),
    'apps/integrations/email_provider_events.py::record_provider_event::get_or_create#2': (
        'a8d91e29b6bc6bd95d978e91183cbeeac7edc5dbfff0ce229bc2de22f1502167',
        'EmailSuppression has UniqueConstraint(makerspace, address_hash) (integrations/models_suppression.py:24-25) so concurrent get_or_create converge; the row is then re-read select_for_update at lines 33-34 before the conditional update'),
    'apps/integrations/email_provider_events.py::record_provider_event::update#1': (
        'a8d91e29b6bc6bd95d978e91183cbeeac7edc5dbfff0ce229bc2de22f1502167',
        'conditional UPDATE filtered by field__isnull=True (email_provider_events.py:29) is a database-side compare-and-set that stamps bounced_at/complained_at once with a timestamp constant; the quoted lock at line 33 is on EmailSuppression, not EmailLog'),
    'apps/integrations/mail_providers/budget.py::reserve::create#1': (
        '549565b20ff4f1f8f9b9f6b5726d6877eb76d6aa9bb8de30e7369f49d28ababd',
        'the function takes select_for_update (row = Account.objects.select_for_update().get(pk=row.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/mail_providers/budget.py::reserve::get_or_create#1': (
        '549565b20ff4f1f8f9b9f6b5726d6877eb76d6aa9bb8de30e7369f49d28ababd',
        'CloudEmailBudgetAccount.key is unique=True (operations/models_cloud_email.py:6) so concurrent get_or_create converge on one account row; that row is locked select_for_update at line 81 before any reservation is created or changed'),
    'apps/integrations/mail_providers/budget.py::reserve::save#1': (
        '549565b20ff4f1f8f9b9f6b5726d6877eb76d6aa9bb8de30e7369f49d28ababd',
        'the function takes select_for_update (row = Account.objects.select_for_update().get(pk=row.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/messaging/consent.py::_grant::update#1': (
        '2bfdb918ee2a8d78e361670877809a8b8ce299a0bfcbdf3098b34862546ef37b',
        'the function takes select_for_update (space = Makerspace.objects.select_for_update().get(pk=space.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/messaging/correlation.py::claim_canonical_probe::get_or_create#1': (
        'e9967c4daa06f5190c2a6368c7b0af3d1db853f5d1c88f4c330cf8fc83401190',
        'the function takes select_for_update (row, created = MessagingRecipientCorrelation.objects.select_for_update().get_or_create() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/messaging/correlation.py::claim_probe::get_or_create#1': (
        '8e5531626bd7daf753ac164f2aa4f02d0646f81b94b2d63e04754582bb3bbb73',
        'the function takes select_for_update (row, created = MessagingRecipientCorrelation.objects.select_for_update().get_or_create() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/messaging/senders.py::reserve_sender::save#1': (
        '53b82d3600772439d787c72c83278d6f9809ae052e991f795418307aeabb6644',
        'the function takes select_for_update (identity = MessagingSenderIdentity.objects.select_for_update().get(pk=identity.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_api_personal.py::PersonalSelectionView.put::update_or_create#1': (
        'a59171688ed5f35dbfcc88a6706cf372ad737a25b817f90fa75a6d4c8c796e84',
        'notifications.NotificationPreference has UniqueConstraint(makerspace, user, category) (notifications/models_preferences.py:17) so update_or_create converges per cell and writes request-supplied constants under tenant_write; the quoted User lock at line 186 guards a different row'),
    'apps/integrations/notification_builtin.py::claim_email_attempt::save#1': (
        'c401eb5573878f218b854fe67e661545f703b7e9ad00800a085e0509700ae2b7',
        'the function takes select_for_update (current = policy_rows(EmailLog, log.makerspace).select_for_update().get(pk=log.pk,) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_builtin.py::settle_email_attempt::save#1': (
        'e05a40ce5f8ecffaefd2fa54514b06d6b0db08a3e04770251ea93449441f84fe',
        'the function takes select_for_update (current = policy_rows(EmailLog, log.makerspace).select_for_update().get(pk=log.pk,) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_callbacks.py::apply_callback::save#1': (
        'd8fbd950bf3a2be1274398f249ddc798cd50c0d867058d4c0bf30f4fb8f13b2e',
        'the function takes select_for_update (rows = Delivery.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_callbacks.py::apply_callback::update#1': (
        'd8fbd950bf3a2be1274398f249ddc798cd50c0d867058d4c0bf30f4fb8f13b2e',
        'the function takes select_for_update (rows = Delivery.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_configuration.py::configure::create#1': (
        'f9652b53f55a59f378140802ed3f85aafb81ceb119ae2b0df8b60327758d162d',
        'the function takes select_for_update (type(space).objects.select_for_update(no_key=True).get(pk=space.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_configuration.py::configure::save#1': (
        'f9652b53f55a59f378140802ed3f85aafb81ceb119ae2b0df8b60327758d162d',
        'the function takes select_for_update (type(space).objects.select_for_update(no_key=True).get(pk=space.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_configuration.py::configure::update#1': (
        'f9652b53f55a59f378140802ed3f85aafb81ceb119ae2b0df8b60327758d162d',
        'the function takes select_for_update (type(space).objects.select_for_update(no_key=True).get(pk=space.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_delivery_claim.py::claim::save#1': (
        '0dbb4f53bd882723511a1d2110818b5649acadb4ebdbe439c356742c5d77f326',
        'the function takes select_for_update (row = Delivery.objects.select_for_update().get(pk=delivery_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_destination_events.py::apply_destination_event::update#1': (
        '05ea3ba766b3322fd054767e6a8692d126eb9d39efd8c19a543856541aa0c1ef',
        'the function takes select_for_update (current = ChannelConfiguration.objects.select_for_update().get(pk=configuration.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_ingress.py::protect::save#1': (
        '1af84efc274ff6fa310f30b7d9a1dde188616a23f02682eef32492a7bedb61ec',
        'the function takes select_for_update (receipt = NotificationIngress.objects.select_for_update().get(pk=receipt.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_platform_rotation.py::prepare::save#1': (
        '6747d8696e16d19138c5e64ffe22c44cfb886237f9669f112e205670db5dc425',
        'the function takes select_for_update (configs = ChannelConfiguration.objects.select_for_update().filter(channel=channel,) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_platform_rotation.py::prepare::update#1': (
        '6747d8696e16d19138c5e64ffe22c44cfb886237f9669f112e205670db5dc425',
        'the function takes select_for_update (configs = ChannelConfiguration.objects.select_for_update().filter(channel=channel,) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_privacy.py::scrub_account::save#1': (
        '0a387b6ba360a39dc2e6a862be7d63d21115588a16163f2d406467d55a71c565',
        'the function takes select_for_update (for envelope in envelopes.select_for_update().iterator():) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_privacy.py::scrub_account::update#2': (
        '0a387b6ba360a39dc2e6a862be7d63d21115588a16163f2d406467d55a71c565',
        'single UPDATE filtered revoked_at IS NULL (notification_privacy.py:51) writing constants (revoked_at, verification_state=revoked): database-side idempotent, a concurrent revoke only re-sets the same terminal state; the quoted envelope lock guards different rows'),
    'apps/integrations/notification_proofs.py::consume::create#1': (
        '194ce1c06660c503f4d6b875a8b45cdabc21359a56a339620093e30f8d75c0b4',
        'the function takes select_for_update (User.objects.select_for_update().get(pk=owner_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_proofs.py::consume::save#1': (
        '194ce1c06660c503f4d6b875a8b45cdabc21359a56a339620093e30f8d75c0b4',
        'the function takes select_for_update (User.objects.select_for_update().get(pk=owner_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_proofs.py::consume::update#1': (
        '194ce1c06660c503f4d6b875a8b45cdabc21359a56a339620093e30f8d75c0b4',
        'the function takes select_for_update (User.objects.select_for_update().get(pk=owner_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_proofs.py::start::create#1': (
        '71baeeffc5c9a4dfd536d78915c4d504f69a02e935de64b4f4842ea485505653',
        'the function takes select_for_update (user = User.objects.select_for_update().get(pk=user.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_slack_oauth.py::install_challenge::create#1': (
        '43b258ae40d6cce987e9d3d78584701c95938de3c69f689e310e1584d686b025',
        'the function takes select_for_update (config = ChannelConfiguration.objects.select_for_update().get(pk=config.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    # line-messages-02-r2: _retry_failure was removed; its save now happens in _apply_fact.
    'apps/integrations/notification_wa_callback_apply.py::_apply_fact::save#1': (
        'eee10ca0f2edf3ffb961e087b7c42d4cab121baebea97df940c21c3d8954a77f',
        'its only caller apply_whatsapp_callback takes select_for_update (Delivery.objects.filter(wanted, ...).select_for_update(of=("self",))) on the delivery row before calling it, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_wa_twilio_templates.py::refresh_approvals::update#1': (
        '80ed9883e203e74d1cff08076026fd4252763b1c3764a5c994493cf245e0bd9c',
        'the function takes select_for_update (current = rbac.scope_notification_policy(ChannelConfiguration.objects.select_for_update(),) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_whatsapp_consent.py::record_proof_consent::create#1': (
        '5ab2aebde6e955a696771d0dbc563ae98fb884248559e50f6c2ff0e1eb7bdb57',
        'the function takes select_for_update (created_at__lte=received_at).select_for_update().order_by("pk")) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_whatsapp_consent.py::record_proof_consent::update_or_create#1': (
        '5ab2aebde6e955a696771d0dbc563ae98fb884248559e50f6c2ff0e1eb7bdb57',
        'the function takes select_for_update (created_at__lte=received_at).select_for_update().order_by("pk")) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/org_sender.py::update_sender::get_or_create#1': (
        '8574d3761c79a0c2be597c0983ec42ab46eded34c912ba3b7db5a250b6b296b7',
        'the function takes select_for_update (locked = Organization.objects.select_for_update().get(pk=organization.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/push.py::_reserve_staff_attempt::create#1': (
        'cdbc9233aea00ce5c844f4b573b912174d00d5c981a171611d5318bcca4ab636',
        'the function takes select_for_update (space = Makerspace.objects.select_for_update(no_key=True).get(pk=log.makerspace_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/timing_settings.py::update_policy::save#1': (
        '0a9a97d9e388bd9518dbdef06d06589657bcc6ec1d8bd32516e7ecc143d89ba1',
        'the function takes select_for_update (policy = NotificationTimingPolicy.objects.filter(makerspace=space).select_for_update().fir) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/views_push.py::PushDeviceListCreateView.post::save#1': (
        '90563b41bb324d33ddc8cf7a2efa82e3292fa02ace6277e847b0c896d4e0740d',
        'the function takes select_for_update (device = PushDevice.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/inventory/availability_assets.py::move_asset_status::save#1': ('9d3f86c05201b4ae795ccda48709afecab4f427edeb0a4291f9db015e40082e8', 'The caller holds the asset lock. The product lock covers reconciliation and ordinary moves refuse report-held assets.'),
    'apps/inventory/availability_quantities.py::adjust_quantities::create#1': (
        '4bff63d41f374dddcdefc9b0f06168c1aad5dddb70449989d7e00d65adc9cdcc',
        'the function takes select_for_update (locked = InventoryProduct.objects.select_for_update().get(pk=product.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/inventory/availability_requests.py::issue_items::save#1': ('ff74456b3d9b90a86054098d7b8b43d972aca472ef798c25dda132afe63cd0d9', 'The accepted request and its products are locked before availability saves the validated line quantities.'),
    'apps/inventory/availability_requests.py::repair_from_needs_fix::save_stock_change#1': ('c5a8620466617e67325fd562134d9df493c0279bc400aeb2ae2d214aba598097', 'The product lock covers the unallocated shelf count and repairs exclude stock held for report triage.'),
    'apps/inventory/availability_requests.py::reserve_for_request::save_stock_change#1': ('06e0c1c902b9033d2849bf88e69159cea23160957d2a19fcb56a63a562db57c8', 'Products are locked in PK order before reservation tests and writes, including event-only refusals.'),
    'apps/inventory/availability_requests.py::scrap_from_needs_fix::save_stock_change#1': ('32e878fa15f930331c046b46579540d9e89b73ac360f303e4119d76e5b9b4707', 'The product lock covers the unallocated shelf count and scrap excludes stock held for report triage.'),
    'apps/inventory/availability_shop.py::release_hold::save#2': (
        '03e067e62299c6c53b04fa19dbb452412bbc0d0d82041d850a1d357db86ba7a1',
        'the function takes select_for_update (holds = list(ShopCheckoutHold.objects.select_for_update().filter(order=order, released_at_) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/inventory/availability_shop.py::sell::save#4': (
        '347cda409d59456228de7b65aee5c774b17c69a1c3aee6ff59c1298fa81c79de',
        'the function takes select_for_update (holds = {hold.variant_id: hold for hold in ShopCheckoutHold.objects.select_for_update().fi) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/inventory/availability_shop.py::sell::save#5': (
        '347cda409d59456228de7b65aee5c774b17c69a1c3aee6ff59c1298fa81c79de',
        'the function takes select_for_update (holds = {hold.variant_id: hold for hold in ShopCheckoutHold.objects.select_for_update().fi) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/inventory/availability_transfers.py::transfer_available_quantity::save_stock_change#1': (
        '27b3e03e326687c3b3faa68736002808b06526d0d2a7ecd1fddef4a1659d8d18',
        'the function takes select_for_update (for product in InventoryProduct.objects.select_for_update()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/inventory/availability_transfers.py::transfer_available_quantity::save_stock_change#2': (
        '27b3e03e326687c3b3faa68736002808b06526d0d2a7ecd1fddef4a1659d8d18',
        'the function takes select_for_update (for product in InventoryProduct.objects.select_for_update()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/inventory/equipment_use_service.py::_linked_use::create#1': (
        '33585d225622b77893c046a0c7bc0eeabb6e5eb8edbf19690da3849d8faefa83',
        'the function takes select_for_update (maker = Makerspace.objects.select_for_update(nowait=True, no_key=True, of=("self",)).get(p) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/inventory/notify_me.py::subscribe::get_or_create#1': (
        'afbc191ed880b38e9f76a16a9d90019eccc5f22154c09dc609dd0a6b0d89b140',
        'the function takes select_for_update (type(product).objects.select_for_update(), product.makerspace,) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/accounts/services_phone.py::_issue::create#1': (
        '992f7acff59280afd81ff4faceb75543d1bbfcccddf0b580e2bd6ec8339fe73a',
        'User row is locked select_for_update at services_phone.py:87 inside the same transaction.atomic before the cooldown exists() check (line 88) and the challenge insert (line 109), and this is the only creator of PhoneVerificationChallenge, so concurrent issues for one account serialise and cannot both pass the cooldown'),
    'apps/apiclients/views_oauth_apps.py::OAuthAppDetailView.patch::save#1': (
        '54f5968f9c702d2a4ca19174fb9378adf8a38f8f14539071ac82589754236caa',
        'row.application is the Application re-fetched select_for_update at views_oauth_apps.py:159 inside the same transaction.atomic, after the OAuthAppRegistration row lock at line 158, before the save at line 167'),
    'apps/audit/keys.py::advance_attestation_cutover::update#1': (
        '8ca761d133d9a75925a54bee2d06c7669d60dc664f21b47ca4f5f34d76603201',
        'single conditional UPDATE filtered attested_from_id__lt=cutover (keys.py:273) is a database-side compare-and-set that can only raise the cutover, so a stale lower value never overwrites a higher one'),
    'apps/hardware_requests/workflow.py::close_returned_with_issue::save#1': ('94ffdcb800b9032b707814913fbbff36fa8e9e5ecb9ad349306a65cada8f1c2b', 'Triage holds the makerspace, report and request locks and calls this transition only after a confirmed damaged or missing resolution.'),
    'apps/inventory/availability_quarantine.py::quarantine_return::save_stock_change#1': ('a509ffbcedaa1a19c17a1106275dcc0b04ea9fec9213d55266b70014afd9ef10', 'return_self_checkout_items holds the product row lock and this writer refuses quantities above issued stock before creating the triage hold.'),
    'apps/inventory/availability_requests.py::issue_items::save#2': ('ff74456b3d9b90a86054098d7b8b43d972aca472ef798c25dda132afe63cd0d9', 'The reviewed issue workflow selects and locks concrete units in prepare_issue before passing the planned status changes.'),
    'apps/inventory/availability_returns.py::return_items::save_stock_change#1': ('6e70b897b5204f5f6d906db4f5460818365eeb76f5c914d42c6ee447b06c3fe7', 'Availability locks products in PK order and checks issued stock before applying the evidence-backed return buckets.'),
    'apps/inventory/availability_returns.py::return_items::save#1': ('6e70b897b5204f5f6d906db4f5460818365eeb76f5c914d42c6ee447b06c3fe7', 'Reviewed and direct returns hold the makerspace and request locks from resolution validation through line accounting.'),
    'apps/inventory/availability_returns.py::return_self_checkout_items::save#1': ('04017a3f63d0dc2d3870dcd66d25facfbeb79fec365e0501d64dc3f1f4fc96bf', 'Select-for-update locks each outstanding request line before incrementing returned units and recording its quarantine quantity.'),
    'apps/hardware_requests/submission_idempotency.py::SubmissionKey.record::save#1': ('71d58ed2bac6c2e856e0055540425d2d48f03e21f7ca6187fd76bc4d8216c406', 'Submit and direct handout hold the makerspace lock across replay lookup and record fingerprints on the newly created request.'),
}

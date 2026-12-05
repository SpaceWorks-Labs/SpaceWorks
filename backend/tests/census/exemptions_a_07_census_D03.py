"""D03 per-site review, lane A (apps a-l), decision 827: exact key -> (AST fingerprint, site-specific reason)."""
EXEMPTIONS = {
    'apps/admin_api/api_client_views.py::ApiClientDetailView.perform_update::save#1': (
        '039f22447ba57ca20488120ceb25ab59d79b8cc61a524dd23ece35983943ea7c',
        'FIX-840: every PATCH now re-reads the row with ApiClient.objects.select_for_update().get(pk=...) inside the atomic block before serializer.save(), so a stale instance never overwrites a concurrent revoke or rename'),
    'apps/card_designs/font_fetch.py::request_family::update#1': (
        '0a2beb345cffe52c05db6dd8cdd642c88de89e6c9d65845545cc99448f2cccd8',
        'FIX-840: the UPDATE is filtered state=FAILED (compare-and-set in the database) and only a caller whose update matched queues the weight, so a row a concurrent fetch moved to PENDING or READY is never overwritten'),
    'apps/hardware_requests/handover_issue_helpers.py::issue_individual_assets::save#1': (
        'f1775c0802a55ef62c3b9bea62eb26b7ca3cfb4f358bf29fe6a8879cf7d3e171',
        'the function takes select_for_update (QrCode.objects.select_for_update()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    # 1290 sweep: translated box assignment errors; reviewed guard still holds at apps/hardware_requests/handover_workflow.py:39 (makerspace row lock)
    'apps/hardware_requests/handover_workflow.py::assign_box::create#1': (
        '56eca0bcbb642121a52b2c8088e9d45e003098a3a0aa4a180162d96758f33dc1',
        'The transaction locks the makerspace and request before checking ACCEPTED, then locks the active box before checking occupancy. The BoxScan insert records the assignment under those same locks (apps/hardware_requests/handover_workflow.py:39)'),
    'apps/hardware_requests/notification_loan_lifecycle.py::notify::save#1': (
        'a92b04cb59f0ba9f3a4a1bbbf84ae43122368a36c322060e77623adbdbdf2b68',
        'the function takes select_for_update (row = rbac.scope_notification_policy(HardwareRequest.objects.select_for_update(),) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    # 1290 sweep: added account-only renewal scoping; reviewed guard still holds at apps/hardware_requests/renewal_workflow.py:117 (tenant-scoped loan row lock)
    'apps/hardware_requests/renewal_workflow.py::renew_loan::save#1': (
        '34127047adcf40a79d261ced205782bc14c5843316030d9c129ed1635f7ff2ca',
        'Renewal locks the scoped loan FOR UPDATE in the locked makerspace. Member scope requires the exact requester and staff scope is checked for the loan source before eligibility is rechecked and the renewal count and due date are saved (apps/hardware_requests/renewal_workflow.py:117)'),
    'apps/hardware_requests/replay_prepare.py::prepare::create#1': (
        '3ec09b57b5727367332226e221d850532c9fe7e36cd39b22c31a56a39ea7300d',
        'the function takes select_for_update (existing = ReplayCommand.objects.select_for_update().filter(**owner).first()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/hardware_requests/self_checkout_helpers.py::_checkout_box::update#1': (
        'b88cdcaf9ae2bc23e1c33a27b3c0852892a55135709c1f00399880ac4e819a0b',
        'asset_filters is a local dict; dict.update is a pure in-memory call, not a database write'),
    'apps/hardware_requests/self_checkout_helpers.py::_return_request_items::save#1': (
        '0f387e3f1851dbbf5e54e05a25c5e5cc0cdd1fe755305bf4e778f596ebc65466',
        'the function takes select_for_update (items = list(request.items.select_for_update())) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    # 1290 sweep: translated return validation errors; reviewed guard still holds at apps/hardware_requests/self_checkout_returns.py:56 (makerspace row lock)
    'apps/hardware_requests/self_checkout_returns.py::return_tool::create#1': (
        '3cf767264f78aecdac0617bcbd3a03b78fa3aca42fd9fe6958348f60e82b0bde',
        'The transaction locks the makerspace, then reads the CHECKED_OUT loan FOR UPDATE and checks the requester and any contact key. The ReturnEvent insert and returned-state save commit together under those locks (apps/hardware_requests/self_checkout_returns.py:56)'),
    # 1290 sweep: translated return validation errors; reviewed guard still holds at apps/hardware_requests/self_checkout_returns.py:56 (makerspace row lock)
    'apps/hardware_requests/self_checkout_returns.py::return_tool::create#2': (
        '3cf767264f78aecdac0617bcbd3a03b78fa3aca42fd9fe6958348f60e82b0bde',
        'The transaction locks the makerspace and the CHECKED_OUT loan and verifies the borrower. The return QrScanEvent is inserted after the returned-state save under those same locks (apps/hardware_requests/self_checkout_returns.py:56)'),
    # 1290 sweep: translated return validation errors; reviewed guard still holds at apps/hardware_requests/self_checkout_returns.py:56 (makerspace row lock)
    'apps/hardware_requests/self_checkout_returns.py::return_tool::create#3': (
        '3cf767264f78aecdac0617bcbd3a03b78fa3aca42fd9fe6958348f60e82b0bde',
        'The transaction locks the makerspace and the CHECKED_OUT loan and verifies the borrower. When requested, the PublicProblemReport is inserted after the returned-state save in the same transaction (apps/hardware_requests/self_checkout_returns.py:56)'),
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
        '71380113f0d6556c1e0012baaf4ac0219588138749fe3018803e253554f3b3a0',
        '@transaction.atomic and the row comes from _locked (select_for_update) with the scope re-checked after the lock'),
    'apps/hosting_requests/workflow.py::create_invitation::save#1': (
        '22e7a330740bffff1d2455b58b0f0b0ee9605ecd7e4a0f0fa3432c31aae31da4',
        'inserts a brand-new HostingRequest row inside transaction.atomic with a freshly minted token digest; no existing row is read-modified'),
    'apps/hosting_requests/workflow.py::open_by_token::save#1': (
        'dbd0de7008140648a279d4854865bcbec28a694a27cffce9dc873a4ff132a684',
        '@transaction.atomic and the row comes from _locked (select_for_update); the PENDING_VERIFICATION check precedes the transition under the lock'),
    'apps/hosting_requests/workflow.py::reject::save#1': (
        '91d340233ec86eaec12606f465980d8cd67ba457ae7a33816a98b36bc2b59e5e',
        '@transaction.atomic and the row comes from _locked (select_for_update); created_makerspace is checked on the locked row'),
    'apps/hosting_requests/workflow.py::request_changes::save#1': (
        'ec64d01cd94bf007e5122ccb4a77c9ade0828a3c996be6eeea410c628f45ac92',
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
        '9815f9809a4fb239896b1a2b01fd36e2137f54bb99f2b38cb13046047055f365',
        'the function takes select_for_update (makerspace = type(makerspace).objects.select_for_update(no_key=True).get(pk=makerspace.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/dispatch_outbox.py::_reserve_email::save#1': (
        '9815f9809a4fb239896b1a2b01fd36e2137f54bb99f2b38cb13046047055f365',
        'the function takes select_for_update (makerspace = type(makerspace).objects.select_for_update(no_key=True).get(pk=makerspace.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/document_email_state.py::decide::get_or_create#1': (
        '8366cb1e8bdb865e040b707a3ca99d45c223425b1771ed0f1b777be1164ad10e',
        'DocumentEmailIntent has UniqueConstraint(makerspace, document, recipient, intent_key) (integrations/models_document_email.py:22) so concurrent creators converge; the row is locked select_for_update at line 82 before any state transition, all inside tenant_write plus transaction.atomic'),
    'apps/integrations/email_provider_events.py::record_provider_event::get_or_create#2': (
        'e29e352d61950f2bb8badfbdc3319d69b59733492856ea9064fe5471aca38dd2',
        'EmailSuppression has UniqueConstraint(makerspace, address_hash) (integrations/models_suppression.py:24-25) so concurrent get_or_create converge; the row is then re-read select_for_update at lines 33-34 before the conditional update'),
    'apps/integrations/email_provider_events.py::record_provider_event::update#1': (
        'e29e352d61950f2bb8badfbdc3319d69b59733492856ea9064fe5471aca38dd2',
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
        'ca35afad1498c959495074919c69b1684307357e563f2926a21dd26305701353',
        'the function takes select_for_update (identity = MessagingSenderIdentity.objects.select_for_update().get(pk=identity.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_api_personal.py::PersonalSelectionView.put::update_or_create#1': (
        'b6d8febe8d2f1afa72fbf6058ed1c20ccb2adc2dd447864d80e981aa37b84469',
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
        '0f829371d03e8796228281a44b2de8561a6babe8a678e8d7698c9a22900ff3b6',
        'the function takes select_for_update (User.objects.select_for_update().get(pk=owner_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_proofs.py::consume::save#1': (
        '0f829371d03e8796228281a44b2de8561a6babe8a678e8d7698c9a22900ff3b6',
        'the function takes select_for_update (User.objects.select_for_update().get(pk=owner_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_proofs.py::consume::update#1': (
        '0f829371d03e8796228281a44b2de8561a6babe8a678e8d7698c9a22900ff3b6',
        'the function takes select_for_update (User.objects.select_for_update().get(pk=owner_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_proofs.py::start::create#1': (
        '8fdf7544f40fa6ad110c9014b026d1388bf1cf26a1f78e9b7337344856d53af8',
        'the function takes select_for_update (user = User.objects.select_for_update().get(pk=user.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_slack_oauth.py::install_challenge::create#1': (
        '43b258ae40d6cce987e9d3d78584701c95938de3c69f689e310e1584d686b025',
        'the function takes select_for_update (config = ChannelConfiguration.objects.select_for_update().get(pk=config.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_wa_meta_ingress.py::_retry_failure::save#1': (
        '78cc472cfef6d7b3c28757d6b10bfef64dd0991d448e9c46898940b33ef41a38',
        'the function takes select_for_update (for delivery in rows.select_for_update():) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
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
        '8ca20c5f1ae1240bd5ee499eeac834d5230913c18534d82aa29daee61ea797fe',
        'the function takes select_for_update (device = PushDevice.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/inventory/availability_assets.py::move_asset_status::save#1': ('83c1cbdd655779706f7df0e931c64a7b2d348c08be1075326d84d37f5d1481c1', 'contract in the move_asset_status docstring: the caller holds the asset row lock, and all four callers do (admin_api/views_assets.py locks the asset select_for_update before the call, hardware_requests/problem_report_workflow.py, maintenance/repairs/service_state.py and operations/services_transfers.py each read the InventoryAsset FOR UPDATE inside atomic); the product row is locked with InventoryProduct.objects.select_for_update() before bucket counts and asset status are written.'),
    'apps/inventory/availability_quantities.py::adjust_quantities::create#1': (
        'ac5e22955586e15771eb736287fe86ad1c9049b6a5462ba0f6b7103722921b18',
        'the function takes select_for_update (locked = InventoryProduct.objects.select_for_update().get(pk=product.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/inventory/availability_quantities.py::move_available_to_triage_bucket::create#1': (
        '0ea54ce481914851bbf453c61f8e9342331ed2340f9a0977786f913127783b11',
        'the function takes select_for_update (locked = InventoryProduct.objects.select_for_update().get(pk=product.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/inventory/availability_requests.py::issue_items::save#1': (
        '48b2db3fce0b5f2d59ee42d3489a34212653f7f912a17129d1fc862873fd7e7d',
        'request items are children of the request the caller passes in already locked (handover_workflow.py:158-162 locks before issue_items); every InventoryProduct is locked select_for_update in pk order at lines 102-107 before any write'),
    'apps/inventory/availability_requests.py::repair_from_needs_fix::save_stock_change#1': (
        '26b48858bdc81fa44fa8c3cf2d7c43f6af5827c5c7e200d531df35bcf275ec3d',
        'the function takes select_for_update (locked = InventoryProduct.objects.select_for_update().get(pk=product.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/inventory/availability_requests.py::reserve_for_request::save_stock_change#1': (
        '95130611e82a6941e301591e9a2b961665926d4f859e00625b79254646aa6a44',
        'the function takes select_for_update (for product in InventoryProduct.objects.select_for_update()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/inventory/availability_requests.py::return_items::save#1': (
        '4cb8ad31cb241c0653714f9642c1e7608d7bee3f6d2fabc04a6d25a7b045f237',
        'request items belong to the request the callers pass: return_workflow.py:53,70 locked_request under the Makerspace lock; direct_loan_returns.py:90 passes locked.request under the Makerspace lock and the select_for_update PublicToolLoan (lines 61-64); every InventoryProduct is locked select_for_update in pk order at lines 194-199 before any write'),
    'apps/inventory/availability_requests.py::return_items::save_stock_change#1': (
        '4cb8ad31cb241c0653714f9642c1e7608d7bee3f6d2fabc04a6d25a7b045f237',
        'the function takes select_for_update (for product in InventoryProduct.objects.select_for_update()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/inventory/availability_requests.py::scrap_from_needs_fix::save_stock_change#1': (
        '21da39b0ecbe6a4a57e048768d4fd1bf4c29ef945dcef7226ace3d93c37c26cb',
        'the function takes select_for_update (locked = InventoryProduct.objects.select_for_update().get(pk=product.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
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
        '4e5970d0a14715186591eb79499ade7713f7454ce678022cb6997591c4623c46',
        'the function takes select_for_update (for product in InventoryProduct.objects.select_for_update()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/inventory/availability_transfers.py::transfer_available_quantity::save_stock_change#2': (
        '4e5970d0a14715186591eb79499ade7713f7454ce678022cb6997591c4623c46',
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
}

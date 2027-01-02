"""D03 per-site review, lane A (apps a-l), decision 827: exact key -> (AST fingerprint, site-specific reason)."""
EXEMPTIONS = {
    'apps/admin_api/api_client_views.py::ApiClientDetailView.perform_update::save#1': (
        '07d55dbccde262e179324a6e5565694647d6f805a5ccd53fac43066a17fe8033',
        'FIX-840: every PATCH now re-reads the row with ApiClient.objects.select_for_update().get(pk=...) inside the atomic block before serializer.save(), so a stale instance never overwrites a concurrent revoke or rename'),
    'apps/card_designs/font_fetch.py::request_family::update#1': (
        '4a4edf72e544ce10f42d01d90b6bf8c3cc1d92b413f15377cfab3a5c4b3a8747',
        'FIX-840: the UPDATE is filtered state=FAILED (compare-and-set in the database) and only a caller whose update matched queues the weight, so a row a concurrent fetch moved to PENDING or READY is never overwritten'),
    # 1290 sweep: translated box assignment errors; reviewed guard still holds at apps/hardware_requests/handover_workflow.py:39 (makerspace row lock)
    'apps/hardware_requests/handover_workflow.py::assign_box::create#1': ('4c4bbf88d46470ec8bea8d68802bf6db9d4253424204ad7f3d4ffdcafbd9c7d2', 'The makerspace and request locks serialize the box assignment and its append-only scan.'),
    'apps/hardware_requests/notification_loan_lifecycle.py::notify::save#1': (
        'a92b04cb59f0ba9f3a4a1bbbf84ae43122368a36c322060e77623adbdbdf2b68',
        'the function takes select_for_update (row = rbac.scope_notification_policy(HardwareRequest.objects.select_for_update(),) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    # 1290 sweep: added account-only renewal scoping; reviewed guard still holds at apps/hardware_requests/renewal_workflow.py:117 (tenant-scoped loan row lock)
    'apps/hardware_requests/renewal_workflow.py::renew_loan::save#1': (
        '1838a0339fa1fc6b295fb2ba1e3c31a577f25fa8e31cb2926f6b7a5c9286f08f',
        'Renewal locks the scoped loan FOR UPDATE in the locked makerspace. Member scope requires the exact requester and staff scope is checked for the loan source before eligibility is rechecked and the renewal count and due date are saved (apps/hardware_requests/renewal_workflow.py:117)'),
    'apps/hardware_requests/replay_prepare.py::prepare::create#1': (
        '574ab9998b867522e3dc170ed40d2e0ecf704a9497f87994b5ef330778051e75',
        'the function takes select_for_update (existing = ReplayCommand.objects.select_for_update().filter(**owner).first()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/hardware_requests/self_checkout_helpers.py::_checkout_box::update#1': ('8e7a76d89b9d9d24b7bc6c2a2fa3d34bd1201a15503e12bc575bfa62dc7fc38e', 'Checkout locks the tenant, box and selected assets before issuing stock and setting the scoped units to issued.'),
    # 1290 sweep: translated return validation errors; reviewed guard still holds at apps/hardware_requests/self_checkout_returns.py:56 (makerspace row lock)
    'apps/hardware_requests/self_checkout_returns.py::return_tool::create#1': ('764e39e3b7a1eb60a20bbc9a9934b5cb3f318389002836b0cfae5d9e7f1786fa', 'The locked makerspace servability check, active QR loan and single-use evidence checks precede the return event.'),
    # 1290 sweep: translated return validation errors; reviewed guard still holds at apps/hardware_requests/self_checkout_returns.py:56 (makerspace row lock)
    'apps/hardware_requests/self_checkout_returns.py::return_tool::create#2': ('764e39e3b7a1eb60a20bbc9a9934b5cb3f318389002836b0cfae5d9e7f1786fa', 'The append-only return scan uses the locked QR and owned loan in the transaction that records the return.'),
    # 1290 sweep: translated return validation errors; reviewed guard still holds at apps/hardware_requests/self_checkout_returns.py:56 (makerspace row lock)
    'apps/hardware_requests/self_checkout_returns.py::return_tool::create#3': ('764e39e3b7a1eb60a20bbc9a9934b5cb3f318389002836b0cfae5d9e7f1786fa', 'The report is inserted in the same locked loan transaction as its inventory hold and return evidence.'),
    'apps/hardware_requests/waitlist.py::join::create#1': (
        '334dbe803b058382e9f7a676dacdb16a99091bb2d897e47773ac436793500789',
        'the function takes select_for_update (product = type(product).objects.select_for_update().get(pk=product.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/hosting_requests/retention.py::_redact_batch::update#1': (
        '2ebf54e5f4e3537cb846be43e221049cff912af09d56eef064a48fee8c8a0799',
        'rows chosen by _locked_ids with select_for_update(skip_locked=True) inside transaction.atomic; the redaction writes constants (REDACTED_VALUES, now) so a repeat is a no-op'),
    'apps/hosting_requests/workflow.py::accept::save#1': (
        '375176dfcddaf6f1836aaaf1fb2ea65a529f66d92fcf69499dc503fc439a7f1c',
        '@transaction.atomic and the row comes from _locked (select_for_update); _transition validates the state machine on the locked row'),
    'apps/hosting_requests/workflow.py::cancel_invitation::save#1': (
        'f48900b753ae1334dba286ca1245fd318162095593245531b8674f8a8f8eb014',
        '@transaction.atomic and the row comes from _locked (select_for_update) with the scope re-checked after the lock'),
    'apps/hosting_requests/workflow.py::create_invitation::save#1': (
        '9ed7fd2027938e35fec33e8689eeeb333a62e7390dfc2b296da327dfe593c81d',
        'inserts a brand-new HostingRequest row inside transaction.atomic with a freshly minted token digest; no existing row is read-modified'),
    'apps/hosting_requests/workflow.py::open_by_token::save#1': (
        'dbd0de7008140648a279d4854865bcbec28a694a27cffce9dc873a4ff132a684',
        '@transaction.atomic and the row comes from _locked (select_for_update); the PENDING_VERIFICATION check precedes the transition under the lock'),
    'apps/hosting_requests/workflow.py::reject::save#1': (
        '91d340233ec86eaec12606f465980d8cd67ba457ae7a33816a98b36bc2b59e5e',
        '@transaction.atomic and the row comes from _locked (select_for_update); created_makerspace is checked on the locked row'),
    'apps/hosting_requests/workflow.py::request_changes::save#1': (
        '69abde18f75d0b065f2503288afb6a7b5c382b50cfe1e5ded7f17eb73ee1ceea',
        '@transaction.atomic and the row comes from _locked (select_for_update) before the state change and token rotation'),
    'apps/hosting_requests/workflow.py::resubmit::save#1': (
        'c8042d18f5a2ca611490315517df06bc1ea79493011708af0769d7fc9cd5b940',
        '@transaction.atomic and the row comes from _locked (select_for_update); status must still be CHANGES_REQUESTED under the lock'),
    # 1290 sweep: re-pin ID programme card insertion; reviewed guard still holds at apps/id_programmes/models.py:128 (partial unique constraint for programme and user)
    'apps/id_programmes/cards.py::add::create#1': (
        '180533a93ce4a60c89f7c3b47a51ff83eda0b3e0e4d54ec65f574b8ae9b7a86a',
        'The atomic insert checks programme email and user duplicates. The partial unique constraints reject a concurrent duplicate for a nonempty email digest at apps/id_programmes/models.py:124 or a non-null user (apps/id_programmes/models.py:128)'),
    'apps/id_programmes/cards.py::decide::save#1': (
        '0fbd2397b956c081132e80a3e33d32eb6afb15a0de261b4cf05667f7c82dda8e',
        '@transaction.atomic; IdProgramme and the selected IdProgrammeCard rows are taken select_for_update before _apply/assign/save'),
    'apps/id_programmes/cards.py::edit::save#1': (
        'f2a1fe7ba687d619e51105d636d9abfb3f7f7b7ceb5b2b1575823a4bcbe36099',
        'save(update_fields) writes only the name/answers values supplied in the request (no value derived from an earlier read), so interleaved edits are last-writer-wins on those fields by design'),
    'apps/id_programmes/numbering.py::assign::save#1': (
        '17a183861d146afbab9736eecf4304ada20cb0ae300b3e7c1190933316aec9d3',
        'docstring contract: caller holds the programme row lock; its only caller decide() takes IdProgramme select_for_update first, so next_sequence is read and written under that lock'),
    'apps/id_programmes/services.py::create::get_or_create#1': (
        '2aea4a9daa6e6dc789fad267b0dc9b71027c0d2513e953c8367efbc5ca1da5da',
        '@transaction.atomic; inserts a new IdProgramme whose slug is guarded by uniq_id_programme_slug, and the card design is found-or-created through resolution.get_or_create (savepoint plus IntegrityError fallback)'),
    'apps/id_programmes/views.py::OrganizationProgrammeListView.post::create#1': (
        '2fd462d4b39500d9e7cd4afe1cfd30a8f2ad73f03724d01292be016b9cfaad57',
        'false positive for a write: .create is the call to services.create (itself @transaction.atomic and guarded by uniq_id_programme_slug), no model row is touched in the view'),
    'apps/id_programmes/views.py::ProgrammeDesignView.get::get_or_create#1': (
        '0c9c088903046cee6eff9f27f9f73be1e015d17885c45f13f713c384d7b3412d',
        "get_or_create is card_designs.resolution.get_or_create: the insert runs in a savepoint and a concurrent creator's IntegrityError re-reads the existing design row"),
    'apps/integrations/broadcasts_delivery.py::retry::save#1': (
        'd370d44089a055464a5e38e097ece1ba1f6a5675d0cc1d2fa8344b60b3ab82ba',
        'the function takes select_for_update (makerspace = Makerspace.objects.select_for_update().get(pk=log.makerspace_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/broadcasts_worker.py::broadcast_batch::get_or_create#1': (
        '8aa3441f54c9af708dfa035a5af7da816fa5bef7c274f4ee79c6fc140b8e02fd',
        'the function takes select_for_update (makerspace = Makerspace.objects.select_for_update().get(pk=candidate.makerspace_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/broadcasts_worker.py::broadcast_batch::save#1': (
        '8aa3441f54c9af708dfa035a5af7da816fa5bef7c274f4ee79c6fc140b8e02fd',
        'the function takes select_for_update (makerspace = Makerspace.objects.select_for_update().get(pk=candidate.makerspace_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/dispatch_outbox.py::_reserve_email::create#1': (
        '3ebb67d0538fe2d407d2e3072a9e28168c74aa12c3216379868efa7834a3528c',
        'the function takes select_for_update (makerspace = type(makerspace).objects.select_for_update(no_key=True).get(pk=makerspace.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/dispatch_outbox.py::_reserve_email::save#1': (
        '3ebb67d0538fe2d407d2e3072a9e28168c74aa12c3216379868efa7834a3528c',
        'the function takes select_for_update (makerspace = type(makerspace).objects.select_for_update(no_key=True).get(pk=makerspace.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/document_email_state.py::decide::get_or_create#1': (
        '8891f12ad2959bf38aa851618a0601c8a83d0db3291b9aa64390f2e026d48be9',
        'DocumentEmailIntent has UniqueConstraint(makerspace, document, recipient, intent_key) (integrations/models_document_email.py:22) so concurrent creators converge; the row is locked select_for_update at line 82 before any state transition, all inside tenant_write plus transaction.atomic'),
    'apps/integrations/email_provider_events.py::record_provider_event::get_or_create#2': (
        'a8d91e29b6bc6bd95d978e91183cbeeac7edc5dbfff0ce229bc2de22f1502167',
        'EmailSuppression has UniqueConstraint(makerspace, address_hash) (integrations/models_suppression.py:24-25) so concurrent get_or_create converge; the row is then re-read select_for_update at lines 33-34 before the conditional update'),
    'apps/integrations/email_provider_events.py::record_provider_event::update#1': (
        'a8d91e29b6bc6bd95d978e91183cbeeac7edc5dbfff0ce229bc2de22f1502167',
        'conditional UPDATE filtered by field__isnull=True (email_provider_events.py:29) is a database-side compare-and-set that stamps bounced_at/complained_at once with a timestamp constant; the quoted lock at line 33 is on EmailSuppression, not EmailLog'),
    'apps/integrations/mail_providers/budget.py::reserve::create#1': (
        '59ed71b5f92afd059ccb53fff5eca8e8eba12738160ecd403699c359612ed3da',
        'the function takes select_for_update (row = Account.objects.select_for_update().get(pk=row.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/mail_providers/budget.py::reserve::get_or_create#1': (
        '59ed71b5f92afd059ccb53fff5eca8e8eba12738160ecd403699c359612ed3da',
        'CloudEmailBudgetAccount.key is unique=True (operations/models_cloud_email.py:6) so concurrent get_or_create converge on one account row; that row is locked select_for_update at line 81 before any reservation is created or changed'),
    'apps/integrations/mail_providers/budget.py::reserve::save#1': (
        '59ed71b5f92afd059ccb53fff5eca8e8eba12738160ecd403699c359612ed3da',
        'the function takes select_for_update (row = Account.objects.select_for_update().get(pk=row.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/messaging/consent.py::_grant::update#1': (
        '7554992beb2ac1551494f26f83b89925f3082365f7894283c5a4bc94739233ef',
        'the function takes select_for_update (space = Makerspace.objects.select_for_update().get(pk=space.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/messaging/correlation.py::claim_probe::get_or_create#1': (
        '8079ca5c02a293db78bdde8da51728bc8f6ce8a11933a094a1e6289f24f3c56d',
        'the function takes select_for_update (row, created = MessagingRecipientCorrelation.objects.select_for_update().get_or_create() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/messaging/senders.py::reserve_sender::save#1': (
        '53b82d3600772439d787c72c83278d6f9809ae052e991f795418307aeabb6644',
        'the function takes select_for_update (identity = MessagingSenderIdentity.objects.select_for_update().get(pk=identity.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_api_personal.py::PersonalSelectionView.put::update_or_create#1': (
        'c196e4f3cc6bd87302de23b9f270b5fc337cee6b488840e9875d1a662b57b6f0',
        'notifications.NotificationPreference has UniqueConstraint(makerspace, user, category) (notifications/models_preferences.py:17) so update_or_create converges per cell and writes request-supplied constants under tenant_write; the quoted User lock at line 186 guards a different row'),
    'apps/integrations/notification_builtin.py::claim_email_attempt::save#1': (
        '501fc61ca209ee84a04b49e4e3c5bcefd2986170e40238cbc0cc0d9c802ab39a',
        'the function takes select_for_update (current = policy_rows(EmailLog, log.makerspace).select_for_update().get(pk=log.pk,) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_builtin.py::settle_email_attempt::save#1': (
        'fddabd5092202aac679067b761643185ac7f798b8333831c5372cfade4f5964a',
        'the function takes select_for_update (current = policy_rows(EmailLog, log.makerspace).select_for_update().get(pk=log.pk,) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_callbacks.py::apply_callback::save#1': (
        '39864c55aa8aeab9139a0dc0d51bf39a5b45f7afb91c1a421985f992aaf22d83',
        'the function takes select_for_update (rows = Delivery.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_callbacks.py::apply_callback::update#1': (
        '39864c55aa8aeab9139a0dc0d51bf39a5b45f7afb91c1a421985f992aaf22d83',
        'the function takes select_for_update (rows = Delivery.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_configuration.py::configure::create#1': (
        '1df540dfaf1146bb3857732d8acc4b365617250e76b6443a5a6382ec6553d65a',
        'the function takes select_for_update (type(space).objects.select_for_update(no_key=True).get(pk=space.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_configuration.py::configure::save#1': (
        '1df540dfaf1146bb3857732d8acc4b365617250e76b6443a5a6382ec6553d65a',
        'the function takes select_for_update (type(space).objects.select_for_update(no_key=True).get(pk=space.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_configuration.py::configure::update#1': (
        '1df540dfaf1146bb3857732d8acc4b365617250e76b6443a5a6382ec6553d65a',
        'the function takes select_for_update (type(space).objects.select_for_update(no_key=True).get(pk=space.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_delivery_claim.py::claim::save#1': (
        '5a43785241209b6853a79ffde2075fef1b44c20e1663b8dca49b1cc372c14815',
        'the function takes select_for_update (row = Delivery.objects.select_for_update().get(pk=delivery_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_destination_events.py::apply_destination_event::update#1': (
        '86a68c217fde07e39045c270b6fb619b8126e9c376c460663172e2faac438cd5',
        'the function takes select_for_update (current = ChannelConfiguration.objects.select_for_update().get(pk=configuration.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_platform_rotation.py::prepare::save#1': (
        '26d4c348008840b921a789841d42bdc4f44b9c4b7b2220530f71cf8e311c42be',
        'the function takes select_for_update (configs = ChannelConfiguration.objects.select_for_update().filter(channel=channel,) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_platform_rotation.py::prepare::update#1': (
        '26d4c348008840b921a789841d42bdc4f44b9c4b7b2220530f71cf8e311c42be',
        'the function takes select_for_update (configs = ChannelConfiguration.objects.select_for_update().filter(channel=channel,) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_privacy.py::scrub_account::save#1': (
        '4b7f2b0c3f2aeb51ff42bdb03fbb16285717d3cab70cff0c516f5798a0c0865a',
        'the function takes select_for_update (for envelope in envelopes.select_for_update().iterator():) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_privacy.py::scrub_account::update#2': (
        '4b7f2b0c3f2aeb51ff42bdb03fbb16285717d3cab70cff0c516f5798a0c0865a',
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
        'e91d8ff95ef2fd7f3c0ad54ef1c25ecee7dda819ca8320b343e8ba210021e5a9',
        'the function takes select_for_update (config = ChannelConfiguration.objects.select_for_update().get(pk=config.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    # line-messages-02-r2: _retry_failure was removed; its save now happens in _apply_fact.
    'apps/integrations/notification_wa_callback_apply.py::_apply_fact::save#1': (
        'eee10ca0f2edf3ffb961e087b7c42d4cab121baebea97df940c21c3d8954a77f',
        'its only caller apply_whatsapp_callback takes select_for_update (Delivery.objects.filter(wanted, ...).select_for_update(of=("self",))) on the delivery row before calling it, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_wa_twilio_templates.py::refresh_approvals::update#1': (
        'b799bb7d1a8207b5b44b88b21b39234b6dd4a64c4cc86c1cc573aae5a1d6dd48',
        'the function takes select_for_update (current = rbac.scope_notification_policy(ChannelConfiguration.objects.select_for_update(),) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_whatsapp_consent.py::record_proof_consent::create#1': (
        'cf4770587c9f5bb6f4f475c339e629ab143bcddb074e5652090accebfafdb118',
        'the function takes select_for_update (created_at__lte=received_at).select_for_update().order_by("pk")) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/notification_whatsapp_consent.py::record_proof_consent::update_or_create#1': (
        'cf4770587c9f5bb6f4f475c339e629ab143bcddb074e5652090accebfafdb118',
        'the function takes select_for_update (created_at__lte=received_at).select_for_update().order_by("pk")) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/org_sender.py::update_sender::get_or_create#1': (
        '656d7e2bb67748aa834f06707947fd75743731144c663f596a415e2bc8a9e970',
        'the function takes select_for_update (locked = Organization.objects.select_for_update().get(pk=organization.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/push.py::_reserve_staff_attempt::create#1': (
        '4e8e439e60cfd75121f829ad1a2ec48a0d3c767eac2677dd3e6baa4d70d86779',
        'the function takes select_for_update (space = Makerspace.objects.select_for_update(no_key=True).get(pk=log.makerspace_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/timing_settings.py::update_policy::save#1': (
        '271314ac5b95bb87dd2c1c60af8cf9754446fc3a7ec8b8e44d26e00629f349d2',
        'the function takes select_for_update (policy = NotificationTimingPolicy.objects.filter(makerspace=space).select_for_update().fir) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/integrations/views_push.py::PushDeviceListCreateView.post::save#1': (
        '32b5614c87a6419aaef424626cfffdf6fef1d4c459268534ec7c9088e8a493db',
        'the function takes select_for_update (device = PushDevice.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/inventory/availability_assets.py::move_asset_status::save#1': ('9d3f86c05201b4ae795ccda48709afecab4f427edeb0a4291f9db015e40082e8', 'The caller holds the asset lock. The product lock covers reconciliation and ordinary moves refuse report-held assets.'),
    'apps/inventory/availability_quantities.py::adjust_quantities::create#1': (
        '04cfb07e1d99bbbae236686d432a0f99b8b1173b18de6c8ab4d7effebd16d966',
        'the function takes select_for_update (locked = InventoryProduct.objects.select_for_update().get(pk=product.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/inventory/availability_requests.py::issue_items::save#1': ('ff74456b3d9b90a86054098d7b8b43d972aca472ef798c25dda132afe63cd0d9', 'The accepted request and its products are locked before availability saves the validated line quantities.'),
    'apps/inventory/availability_requests.py::repair_from_needs_fix::save_stock_change#1': ('c5a8620466617e67325fd562134d9df493c0279bc400aeb2ae2d214aba598097', 'The product lock covers the unallocated shelf count and repairs exclude stock held for report triage.'),
    'apps/inventory/availability_requests.py::reserve_for_request::save_stock_change#1': ('06e0c1c902b9033d2849bf88e69159cea23160957d2a19fcb56a63a562db57c8', 'Products are locked in PK order before reservation tests and writes, including event-only refusals.'),
    'apps/inventory/availability_requests.py::scrap_from_needs_fix::save_stock_change#1': ('32e878fa15f930331c046b46579540d9e89b73ac360f303e4119d76e5b9b4707', 'The product lock covers the unallocated shelf count and scrap excludes stock held for report triage.'),
    'apps/inventory/availability_shop.py::release_hold::save#2': (
        '03e067e62299c6c53b04fa19dbb452412bbc0d0d82041d850a1d357db86ba7a1',
        'the function takes select_for_update (holds = list(ShopCheckoutHold.objects.select_for_update().filter(order=order, released_at_) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/inventory/availability_shop.py::sell::save#4': (
        '507e41a0857527a09b93be775180b43fa1a440ca59bd64668891f003945c2fbe',
        'the function takes select_for_update (holds = {hold.variant_id: hold for hold in ShopCheckoutHold.objects.select_for_update().fi) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/inventory/availability_shop.py::sell::save#5': (
        '507e41a0857527a09b93be775180b43fa1a440ca59bd64668891f003945c2fbe',
        'the function takes select_for_update (holds = {hold.variant_id: hold for hold in ShopCheckoutHold.objects.select_for_update().fi) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/inventory/availability_transfers.py::transfer_available_quantity::save_stock_change#1': (
        '27b3e03e326687c3b3faa68736002808b06526d0d2a7ecd1fddef4a1659d8d18',
        'the function takes select_for_update (for product in InventoryProduct.objects.select_for_update()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/inventory/availability_transfers.py::transfer_available_quantity::save_stock_change#2': (
        '27b3e03e326687c3b3faa68736002808b06526d0d2a7ecd1fddef4a1659d8d18',
        'the function takes select_for_update (for product in InventoryProduct.objects.select_for_update()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/inventory/equipment_use_service.py::_linked_use::create#1': (
        '27c58aff9ec4afe008a8c2b62e9663b240fea0f7ef4db732651b08f14f7a7b34',
        'the function takes select_for_update (maker = Makerspace.objects.select_for_update(nowait=True, no_key=True, of=("self",)).get(p) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/inventory/notify_me.py::subscribe::get_or_create#1': (
        '370e52146a4ef8bb013b8d0f674123fb162b7ab38134a554ce4b89f057ffbfcb',
        'the function takes select_for_update (type(product).objects.select_for_update(), product.makerspace,) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/accounts/services_phone.py::_issue::create#1': (
        '4fd71e8e21f67676439cfddd3c63f0535c62bfacb82d2aeda117a7c1f58f0e60',
        'User row is locked select_for_update at services_phone.py:87 inside the same transaction.atomic before the cooldown exists() check (line 88) and the challenge insert (line 109), and this is the only creator of PhoneVerificationChallenge, so concurrent issues for one account serialise and cannot both pass the cooldown'),
    'apps/apiclients/views_oauth_apps.py::OAuthAppDetailView.patch::save#1': (
        '843491a7afe2302aefb66c518a70ec6f2cc2278c9de82d5d6786c06557ea6768',
        'row.application is the Application re-fetched select_for_update at views_oauth_apps.py:159 inside the same transaction.atomic, after the OAuthAppRegistration row lock at line 158, before the save at line 167'),
    'apps/audit/keys.py::advance_attestation_cutover::update#1': (
        '8ca761d133d9a75925a54bee2d06c7669d60dc664f21b47ca4f5f34d76603201',
        'single conditional UPDATE filtered attested_from_id__lt=cutover (keys.py:273) is a database-side compare-and-set that can only raise the cutover, so a stale lower value never overwrites a higher one'),
    'apps/hardware_requests/workflow.py::close_returned_with_issue::save#1': ('bd67c0e42a2e161d4d29391e1b82e815f5fff0821a3789e89ab5b4380c22fbcc', 'Triage holds the makerspace, report and request locks and calls this transition only after a confirmed damaged or missing resolution.'),
    'apps/inventory/availability_quarantine.py::quarantine_return::save_stock_change#1': ('a509ffbcedaa1a19c17a1106275dcc0b04ea9fec9213d55266b70014afd9ef10', 'return_self_checkout_items holds the product row lock and this writer refuses quantities above issued stock before creating the triage hold.'),
    'apps/inventory/availability_requests.py::issue_items::save#2': ('ff74456b3d9b90a86054098d7b8b43d972aca472ef798c25dda132afe63cd0d9', 'The reviewed issue workflow selects and locks concrete units in prepare_issue before passing the planned status changes.'),
    'apps/inventory/availability_returns.py::return_items::save_stock_change#1': ('6e70b897b5204f5f6d906db4f5460818365eeb76f5c914d42c6ee447b06c3fe7', 'Availability locks products in PK order and checks issued stock before applying the evidence-backed return buckets.'),
    'apps/inventory/availability_returns.py::return_items::save#1': ('6e70b897b5204f5f6d906db4f5460818365eeb76f5c914d42c6ee447b06c3fe7', 'Reviewed and direct returns hold the makerspace and request locks from resolution validation through line accounting.'),
    'apps/inventory/availability_returns.py::return_self_checkout_items::save#1': ('04017a3f63d0dc2d3870dcd66d25facfbeb79fec365e0501d64dc3f1f4fc96bf', 'Select-for-update locks each outstanding request line before incrementing returned units and recording its quarantine quantity.'),
    'apps/hardware_requests/submission_idempotency.py::SubmissionKey.record::save#1': ('71d58ed2bac6c2e856e0055540425d2d48f03e21f7ca6187fd76bc4d8216c406', 'Submit and direct handout hold the makerspace lock across replay lookup and record fingerprints on the newly created request.'),
}

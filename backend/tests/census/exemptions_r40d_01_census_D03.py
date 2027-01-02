"""Reviewed D03 reasons for writes new on 31 December (part 1): each names what stops two callers."""

EXEMPTIONS = {
    'apps/payments/checkout_expiry.py::release_failed_checkout::save#1': (
        'f2543ce4377102391e4d41f1dbf91e70bd3234e535038bf84bfb516a40743480',
        'Its callers hold the Payment row FOR UPDATE: release_polled_failure re-reads status and session id under lock_audited_rows, and the Stripe webhook selects the row for update after lock_makerspace; the function itself returns unless still PENDING on that session.',
    ),
    'apps/payments/closed_sessions.py::_store_closed::save#1': (
        'a4bcce44b8c42c3e24d57fc590f66566c60e514fccce047f0006fb5ea6ff03f0',
        "lock_makerspaces on the charge's space, then the row is selected again FOR UPDATE and only if it still names the same checkout session; a page replaced meanwhile finds no row.",
    ),
    'apps/payments/connect.py::update_account_status::save#1': (
        '41a912cbd8b9d9858b6aac4ba39e33ca8ad79bc2cfb86655ba49f492229387d5',
        'Writes the four Connect status columns of a settings row every caller holds FOR UPDATE (webhook lock_audited_rows, checkout and mobile intent select_for_update after the space lock, the OAuth callback); the values come from the provider fetch, nothing is derived from the old row.',
    ),
    'apps/payments/donations/pledges.py::cancel_locked::save#1': (
        '96939e2fedb65cc0166bb7ae1ac498f78236d91c355ef43bae5eb44da25b5f1f',
        "cancel_locked writes a pledge its two callers hold FOR UPDATE (change_pledge after require_fundraising_locked, account deletion's select_for_update over the person's pledges).",
    ),
    'apps/payments/donations/serializers_staff.py::CampaignSerializer.create::create#1': (
        'e8018a9203a187cb670a7031894e9ad90924eb43c6df686fafb80cdcbadee189',
        'A plain campaign insert: two equal slugs are refused by the unique constraint donation_campaign_slug_unique, so the earlier free_slug lookup is only a suggestion.',
    ),
    'apps/payments/donations/serializers_staff.py::CampaignSerializer._saved::save#1': (
        'adbf03c26e453ef92ec021ee90eaef4b4a4b1687384ade32458712832aedf160',
        'Runs the serializer save in one transaction and turns the donation_campaign_slug_unique violation into a field error; the database constraint is the guard.',
    ),
    'apps/payments/event_payouts/eligibility_workflow.py::release_lapsed_appeal_locked::create#1': (
        'f5b6fccbfd3ed81591c6849cefb2a9bb5e990a045a67a361dc4be40377314f84',
        'Each appeal hold is selected FOR UPDATE before its release marker is added, under the reimbursement command locks, with the obligation row locked by close_award_locked.',
    ),
    'apps/payments/event_payouts/eligibility_workflow.py::release_lapsed_appeal_locked::save#1': (
        'f5b6fccbfd3ed81591c6849cefb2a9bb5e990a045a67a361dc4be40377314f84',
        'The obligation was selected FOR UPDATE by close_award_locked before it reached here, and the appeal holds are re-read after the releases, so the status and version bump see the final holds.',
    ),
    'apps/payments/gateway_poll.py::_abandon::save#1': (
        'c2efa9f398d0bf78bb56ca230485706a63412539aee6e094857091fa500a6568',
        'The provider is asked first; then lock_audited_rows takes the space and the Payment FOR UPDATE and re-reads status, expiry stamp, rail and that the closed answer still covers this row.',
    ),
    'apps/payments/refund_dispatch_lookup.py::_back_off::update#1': (
        'd78eff18efe83a697976a4b95c668f106a1c9fa3c9e34390cce537cf48b8c664',
        'One compare-and-set UPDATE on status, external id and the previous dispatch_attempted_at; only the caller that moved the stamp writes the blocked audit entry.',
    ),
    'apps/payments/refund_reversal.py::record_late_failure::create#1': (
        'f9e4a9a6533824e509ea75123b84896bbf5ac4b973834029a59dd2c8f8d475dd',
        'settle_refund holds the space, Payment and Refund FOR UPDATE; the existing-correction check runs under the refund lock, so a replayed failure adds no second correction row.',
    ),
    'apps/payments/refund_reversal.py::_add_failed_amount::save#1': (
        '51d1009e47dbfdb78ae3dd5a7efe8e8862ccc2b6c8a03c38f4b92557c08f8ccc',
        'The active refund case is read FOR UPDATE and every refund-case writer holds the Payment row lock, so the new due amount is computed from the current one.',
    ),
    'apps/payments/services_connect_webhooks.py::_apply_account_event::save#1': (
        '2e8681ffb7abeb6e85ceb29629ffecf4873776b2b368505fdcbc7ce2e76c6afd',
        'lock_audited_rows takes the space then the settings row FOR UPDATE; the event is recorded once per space and the disconnected state is read from the locked row before anything overwrites it.',
    ),
    'apps/payments/services_refund_cases.py::approve_released_cases::save#1': (
        '27f780add331801a64b5b774f568d05752b72df5243a68064f0d184c122be7ef',
        'Reached only from settle_refund, which holds the space, the Payment and the Refund rows while the released cases are read and approved; nothing else can change the case amounts meanwhile.',
    ),
    'apps/payments/services_refund_cases.py::_open_rest::create#1': (
        '1ad70de96bdc5a2fd0f1cb079ee41281c543f195dfbc7d60af2d734d91fde47c',
        "The has-a-DUE-case question and the insert run under the Payment row lock that settle_refund holds, the lock every writer of this charge's cases takes.",
    ),
    'apps/shop/services_cash.py::close_cash::save#1': (
        '14713ef82f4c0016b69be924b016559b72b4132baebb90d24c8ff38724cc83ef',
        'The space is locked first, then the till session FOR UPDATE; OPEN is checked under that lock, so a second close is refused and the expected cash is counted once.',
    ),
    'apps/shop/services_orders.py::mark_ready::save#1': (
        'fd7e1a29686bb66f1d6997b3a1d7c728bd50ee20d43aa0210f8aee50da83a222',
        '_locked takes the space and the order FOR UPDATE; the PAID check reads that row, so a second press cannot notify twice.',
    ),
    'apps/shop/services_orders.py::move_event_pickup_to_space::save#1': (
        '97962da22ebb2de17f74432308064d6acb4287f35e8261324c87eac194b0b748',
        'Order locked space first by _locked; the replay, active and pickup checks all read the locked row before the pickup columns change.',
    ),
    'apps/shop/services_orders.py::collect::save#1': (
        '9ad005c315d41906842f9ff79a2639a605937a17092908ca885def8a6a4da791',
        'Order locked space first by _locked; code and paid status are checked on the locked row, so only one hand-over can set collected_by.',
    ),
    'apps/shop/services_orders.py::cancel_uncollected::save#1': (
        'feca98befb9cf449e26cd28f6cc024f8eadfe6ec19e0214549111120963e31a7',
        'Order locked space first by _locked; status and waiting window are read under that lock, so stock is returned and the refund case opened once.',
    ),
    'apps/shop/services_returns.py::record_return::save#2': (
        '2ece8dc46aef265a85e71993402a29870fb54baf49da23e0336c6c9edc7b2cf2',
        'The space then the order FOR UPDATE; already-returned quantities and the idempotency replay are read under that lock, so two returns cannot take back more than was sold.',
    ),
    'apps/shop/tasks.py::remind::save#1': (
        'c3d4a0d73875efeb09031ca33f1add4a62bdc493fad5d4372ae8fda0ce69ec2f',
        'The order is re-selected FOR UPDATE under the space lock with reminders_sent below two, and the step is compared on that row before it is raised.',
    ),
    'apps/hardware_requests/contact_verification.py::consume_code::save#1': (
        'ec34d38c1c97453ea5336bc52dcf775c4c1ebe48d627b7a87d20a0b05400264c',
        'lock_makerspaces on the space, then the newest challenge FOR UPDATE; spending and the failed-attempt count change only on that locked row.',
    ),
    'apps/hardware_requests/handover_workflow.py::issue_request::save#1': (
        '3fbc26dc7d96410e7b362e664529846694af43124da205a1f81393da46999c4e',
        'lock_makerspace then locked_request (request FOR UPDATE); ACCEPTED is asked again under the lock before gates, stock movement and the status write.',
    ),
    'apps/hardware_requests/replay_claims.py::release::update#1': (
        '439d19a9c8d549fa82bab6a35593e58a26e7a9822272bd32c8f6c7f099193d52',
        'One UPDATE filtered by CLAIMED and this claim token after locking the space, so a stale executor matches no row.',
    ),
    'apps/hardware_requests/replay_serializers.py::hide_private_failure::update#1': (
        '0402c19b36e7df486e762e63eb9fc7f9097795496f3f19f78a45ba28867d9a66',
        'Not a database write: data is the response dictionary whose failure code is replaced for this viewer.',
    ),
    'apps/hardware_requests/request_lifecycle.py::_close::save#1': (
        'a4c79dce148535d71205efad9c164cf4ca1440cc3a80f5b588d6045895c8ce18',
        'Both callers lock the request with locked_request and check its status (CANCELLABLE, or ACCEPTED and past pickup_until) before calling _close.',
    ),
    'apps/hardware_requests/request_workflow.py::accept_request::save#2': (
        '0d6019271f7f5cd75ca4766d8824d50150d7db0122ddc2f479103352402beb06',
        'lock_makerspace, then locked_request; PENDING_APPROVAL is checked on the locked row and the item quantities are written under it.',
    ),
    'apps/hardware_requests/request_workflow.py::reject_request::save#1': (
        'f418cd44fd8d8a2985f3877198d0ee1f6bde412416cf1bdc58ead73ca778ca0d',
        'locked_request takes the space lock and then the request FOR UPDATE; the pending check is made on that row, so accept and reject cannot both win.',
    ),
    'apps/hardware_requests/self_checkout_returns.py::return_tool::save#1': (
        '764e39e3b7a1eb60a20bbc9a9934b5cb3f318389002836b0cfae5d9e7f1786fa',
        'The space, the QR code and the CHECKED_OUT loan are locked in one transaction; a second return finds no checked-out loan.',
    ),
    'apps/inventory/availability_shop_restore.py::unlink_variants::update#1': (
        '9a0ecf47d47982c41c646b20b35d08574f38409d3bf059876fba703d076e3c35',
        'Run by the space restore, which owns the transaction and the space row lock; the variants are selected FOR UPDATE in id order before their open holds are released in one UPDATE.',
    ),
    'apps/inventory/availability_shop_restore.py::unlink_variants::update#2': (
        '9a0ecf47d47982c41c646b20b35d08574f38409d3bf059876fba703d076e3c35',
        'Same restore transaction: the variant rows locked just above are unlinked and their held count set to zero in one statement.',
    ),
    'apps/inventory/availability_shop_restore.py::release_closed_loans::update#1': (
        '5b8df61127fbf0166076ad51740ec88ca2ab09c7aa2e55d0e0f5adea00333bee',
        'Run once inside the space restore transaction under the space lock; each product is selected FOR UPDATE in id order and its counts are written from that locked row.',
    ),
    'apps/inventory/availability_shop_restore.py::reapply_shop_movements::update#1': (
        'f5e7ded1758fc49fe96f170854926795e4811e9ee982cc1e96f220091840dc75',
        'The product is selected FOR UPDATE inside the restore transaction and both counts are computed from the locked values, never below zero.',
    ),
    'apps/inventory/availability_shop_restore.py::reapply_shop_movements::create#1': (
        'f5e7ded1758fc49fe96f170854926795e4811e9ee982cc1e96f220091840dc75',
        'The adjustment ledger row is inserted in the same transaction, after the locked product update it records.',
    ),
    'apps/accounts/account_purge.py::_scrub::get_or_create#1': (
        '2a24c6042d9393fd404bb49f7bfe476897be22b2f0a302e393b0b2bb06eb9857',
        'The space, then the user FOR UPDATE; the done-marker is checked under both, so a second purge run creates no second progress row and returns early.',
    ),
    'apps/accounts/account_restore_email.py::_way_in::create#1': (
        '397e5fbe2105dd427e8b004edbd4b70e339b238a400498bfa55c76c3cc4afc12',
        'Called only after restore_locked inside the restore transaction, which holds the account; the reset envelope is locked and consumed there, so one link is made per restore.',
    ),
    'apps/accounts/email_change_undo.py::_use_in_control::create#1': (
        'bd86f2e819d30dc1d190ca5610ab9efe69fc92f719622ff71f3ae966b71666b4',
        "Runs in the superadmin's /control/ save transaction, after the account row was updated there; it only sets that account's password unusable and makes its sign-in link.",
    ),
    'apps/accounts/erasure_catalog.py::scrub_catalogued::save#1': (
        '870471a3601143449dd2414fe60ed47a2f423afbdb2cb3c463ed44cef51150c8',
        'The caller holds the space row and its PII fence (documented and done by the tenant purge); every column gets a fixed erasure value, so two runs write the same result.',
    ),
    'apps/accounts/guest_record.py::set_purge::save#1': (
        '0c4604ffd976aedfefc3f57433828f285471fc8e6f064225a03d63c71508b5f9',
        'Both callers hold the User row FOR UPDATE (settle_guests and approve_guest), where only_known_to was asked just before.',
    ),
    'apps/accounts/guest_record.py::keep_if_known::save#1': (
        '36f64c90b6b998ce47bad2833d58e14a1f90375679d2d3e00504506796d4adb3',
        'settle_guests and the purge preparation lock the User row FOR UPDATE before calling; the pending-purge columns are read from that row and no other space can add a row naming the person meanwhile.',
    ),
    'apps/accounts/ip_guard.py::block::get_or_create#1': (
        '54e229dae0cad61bf3f9bac61596cea1aa0dda1432831d6de221b97027d44a76',
        'get_or_create under select_for_update on the unique ip_key; an existing block is only renewed after its expiry is read from the locked row.',
    ),
    'apps/accounts/management/commands/configure_social_auth.py::Command.handle::get_or_create#1': (
        'a06cc4122e93fa4a5aa847095c5ac3aed727d603dd8f74ea9b55a2ea90074929',
        'Singleton row pk=1 taken with select_for_update().get_or_create inside atomic; the changed fields are computed from that row.',
    ),
    'apps/accounts/management/commands/configure_social_auth.py::Command.handle::save#1': (
        'a06cc4122e93fa4a5aa847095c5ac3aed727d603dd8f74ea9b55a2ea90074929',
        'Saves only the changed social sign-in ids on a copy of the singleton row that is still locked FOR UPDATE, after the lockout check.',
    ),
    'apps/accounts/mfa_hold.py::counted::save#1': (
        '4adf882bff283afc0958bad4b8c3b6ae7b0454a6efaa1ab0dc0ae878d2f7dcd4',
        'Every caller of counted holds the UserMFA row FOR UPDATE (sign-in challenge, re-authentication, merge proof), so the reset of the failure count is not lost.',
    ),
    'apps/accounts/mfa_hold.py::counted::save#2': (
        '4adf882bff283afc0958bad4b8c3b6ae7b0454a6efaa1ab0dc0ae878d2f7dcd4',
        'Same UserMFA row lock: the failed-attempt count is raised from the locked value, so parallel guesses cannot skip the hold.',
    ),
    'apps/accounts/models_user.py::User.save::save#1': (
        '4a358620b23568b24a81a5d8207a9c007b081e208193001d30d3230eca13e987',
        "The model's own save: it writes what the caller asked inside atomic and clears a verification stamp when that address changed; concurrency rules belong to each calling write, which the register lists on its own.",
    ),
    'apps/accounts/profile_photo_storage.py::_attach::create#1': (
        '7414ec20af43c7c3ce3020337eee9473f1c1dc6e6960e242bcda7250435e3a0c',
        'lock_obligation_owner takes the User row before this runs; the existing photo is read FOR UPDATE under it, so two uploads cannot both create one.',
    ),
    'apps/accounts/repeating_ends.py::_end_report_schedules::save#1': (
        '34db840ad8057d6415aa041b756c6db1b7a940372d36d787c685bf7be1a58a9c',
        "The space's report schedules are selected FOR UPDATE in order and the recipient list is filtered from the locked row.",
    ),
    'apps/accounts/security_alerts.py::email_changed::create#1': (
        'b4a1623797fb80a9c255f39469a95f68fbdd830c4c18296a04ac003eeb23590b',
        'Inserts a new security alert with a random digest; nothing is read and then decided, two changes rightly give two alerts.',
    ),
    'apps/accounts/security_alerts.py::email_moved::create#1': (
        'ebb3878b05e1ddc24323c1b04fccc146479d2ba89102ecbba84cf11e4d571db4',
        'Same insert-only alert, without mail; no check precedes it.',
    ),
    'apps/accounts/security_alerts.py::signin_method_linked::create#1': (
        '9fa451281b8a7fb3a2e08b83320e8ee784ecc3e46920925ae7d2a1864090c45d',
        'Same insert-only alert for a newly linked way in; no check precedes it.',
    ),
}

"""Individual, fingerprinted non-temporal candidates; never blanket exclusions."""

# The two payout functions' only temporal scanner signal is call:require_live. That
# helper admits programme/gallery capabilities; it does not read a clock or a
# window. Caller fingerprints and the helper dependency are independently pinned.
# The two report helpers below have only a name match, with no temporal work.
EXEMPTIONS = {
    'apps/events/notices_r2_l2.py::with_payment_due': ('6e0a560d589092545d3e60c7e8e0fc2c2973278253cc3b2a16b70146a70a987a',
        '"due" is the caller\'s yes/no answer to "is money still owed" (None asks payment_due); no instant is read, compared or stored here.'),
    'apps/events/orders_refund_places.py::_over': ('74188d35c90574be3583a9fb97716a55a3965c47f621cb4a108470dffb1a8e5e',
        '"due" is a refund-case money line (EventOrderDue); due.seat_id None means the line names no place. No clock or time value is read.'),
    'apps/events/place_money.py::_declined': ('033167d6c37694ca746c13a1cf583a75aef4f5aabceea5ed94fb790b96e1cb36',
        '"due" is a refund-case money line; it sums declined amounts by seat and reason. No clock or time value is read.'),
    'apps/events/orders_returned.py::case_parts': ('29d81772824ecb4a73d2bd37a410fc26f7cecccc7f643850b0d57d5d1f285b37',
        '"due" is a refund-case money line; the function splits a case into (seat, amount, lowered). No clock or time value is read.'),
    'apps/events/submissions/entry_fees.py::_reinstated_fee': ('ef818d395ff184687b52fb8654ac616b3984031e23228681247bf0e801497398',
        'The only "due" is the refund case voided by void_reversed_due_case; it compares that result with None. No clock or time value is read here.'),
    'apps/admin_api/views_community_minors.py::MinorProfileListView.post': ('434aa521ba8f902ac2a21a669b72eb7fe69a18b72bbbf30adeed26d3c2b82315',
        'guardian_link_due is a yes/no flag ("a link is owed to this guardian"), not an instant; the view reads, compares and stores no time.'),
    'apps/shop/receipts.py::receipt_payload': ('1659594e6944c03aebb706bbb78465a78714dd0b73bb66041b313348d048a2d0',
        '`order.amount_due == order.total` compares money and `issued_at` only copies a stored stamp; no clock is read.'),
    'apps/makerspaces/tasks_membership.py::settle_guest_invite_task': ('a1a94f5a94ad7396f6112e686269652747c4b605d412546a0d1f19eb6c57de8e',
        "Only call:shared_task (its time limits); takes one space's gate and hands the invite to guest_pass_sponsoring.settle_invite, which owns the clock; no clock, comparison or window in this body."),
    'apps/makerspaces/tasks_membership.py::notify_waiver_published_task': ('8a3bb61c2f6a62b623b3ceaa03db46fa07a83cf97848bd46e2cda7b5f19ceab7',
        'Only call:shared_task (its time limits); sends the published-waiver notice to the members who have not accepted it; the waiver is chosen by is_active, not by time.'),
    'apps/makerspaces/waiver_services.py::_announce': ('bf86cf6283373d849935c89517980c6196c23257a34c0ce2d2d2305868675a78',
        'Only call:task; queues the waiver notice at once (no eta or countdown) and logs a broker failure; no clock is read.'),
    'apps/payments/refund_case_dues.py::case_dues': ('1d13b70a8fbe7dba18b7afe9e10e00107061595c71353ec05a134ec6d3a3fafe',
        'Only name and comparison matches: a due is an amount owed, not a date; it compares ids of dues and of moved dues.'),
    'apps/payments/refund_case_filters.py::_cases_with_a_due': ('e1cf181e556b5f68db2dc5fcaf2ec16a042b19fc57336aedaa1034365a23e0b3',
        'Only name and comparison matches: a due is an amount owed, not a date; it keeps the cases whose dues name the event id.'),
    'apps/payments/refund_places.py::refuse_smaller_case': ('061831ec06aa69dc1a6168302467d67ba607a9131f7405c95100fb4d687735dc',
        'The comparisons are money amounts (waiting case, refund asked, balance left); no clock, date or window is read.'),
    'apps/makerspaces/profile_validation.py::validate_timezone': ('79111dd341ec304a76c8ab2cd32047b14490ffffa5d149faaabee74e40c1f41b',
        'Only call:ZoneInfo; checks that a supplied string names an IANA zone and raises otherwise; no clock, comparison or day arithmetic (round 32 lane B).'),
    'apps/makerspaces/profile_validation.py::validate_opening_hours': ('5a409929fe6c93ae2553020ba440fe506473693a3317c7d18c681b360ffd7bea',
        'Only name:opening_hours; validates the shape of supplied weekly/exception hours (ISO date strings, intervals); no clock, zone or window is read (round 32 lane B).'),
    'apps/makerspaces/profile_activity_public.py::_timezone': ('5b4068c591c39ed90e402f7f1b3da1be9a1b65625b14794ce2d8676870928e91',
        'Only call:ZoneInfo; returns the home space zone object (UTC for an account with no home space); reads no clock and does no day arithmetic (round 32 lane B).'),
    'apps/forms_schema/schema_v2.py::validate_schema': ('5c3d572c625d5bd7ddceed16168ff1195f8255406b0501fc7df7eb1fe00c395b',
        'Only call:ZoneInfo; the descriptive event_context block is checked for a valid ISO date and IANA zone name, current values are bound by domain providers; no clock or window (round 32 lane B).'),
    'apps/makerspaces/membership_admission_settings.py::update_settings': ('7838738c3e3770d47b002de3cc0157bcf55d430399450bd505b12ae7e732638f',
        'Only temporal-comparison is configuration-name comparison (rejoin_dues_rule != after_lapse, stored day-count settings); the body reads no clock, date or window (round 32 lane B).'),
    'apps/makerspaces/limits_check.py::check_quota': ('70586ffff7d3d4666f3ab41d57a716b727d48d5099d3945ed48162e44f06f2e0',
        'Only name matches on the quota keys (events_monthly, bookings_monthly); no clock is read here, the monthly window lives in check_space_quota / check_monthly (month_start is proven in quota_cases_census_D04) (round 32 lane B).'),
    'apps/admin_api/cloud_work.py::chunk': ('68c4b3fbfa2fb5cd9a186701c450806b884d435005aa214af4194a377126c397',
        'Only call:now stamps completed_at (failed branch and last page); no comparison, window or boundary decision in this body, the chunk budget is context.check() (round 32 lane B).'),
    'apps/makerspaces/tasks.py::refresh_github_contributions_task': ('147c61b2365d44fa5932373982a0de6f0f93fb4953f930d09447835a3eea2b6f',
        'Only call:shared_task (decorator); the body names no clock, the sync window is decided by github_contributions.due_for_sync (its own census operation) (round 32 lane B).'),
    'apps/makerspaces/tasks.py::verify_github_ownership_task': ('054711752cbe070a038431fa8e78b2179f7f316d112dd81eeb42d3a26e44f343',
        'Only call:shared_task; selects one profile, delegates to verify_ownership / refresh_calendar and invalidates a cache; no clock, comparison or window in this body (round 32 lane B).'),
    'apps/makerspaces/tasks_membership.py::run_membership_renewals_task': ('c64523f935214437e3aab538c4d5eb7e79032731bc79de5463a4b90026ccc686',
        'Only call:shared_task and name matches; the body is a sequence of sweep callees (run_membership_renewals, guest-pass, application-file, freeze sweeps ...) that each own their clock; none is read here (round 32 lane B).'),
    'apps/admin_api/tasks.py::process_bulk_import_job':('3eec2e76b1ddee7595da777c12e1943b66f3caab9f0b361edf2e08ac17535938',
        'Only call:now stamps completed_at on the failure path (plus the shared_task decorator); no comparison, window or boundary decision (round 32 lane B).'),
    "apps/events/judging/peoples_choice_payouts.py::payable": (
        "69a04e0910230c66b829f0ece88b3d607a7370fea8f79d150ad06c9c3a71a366",
        "Only call:require_live; peoples_choice.require_live checks programme/gallery capabilities, not time (pinned in DEPENDENCIES); the added admit_finance_read is a money-authority admission, not a clock or window."),
    "apps/events/judging/peoples_choice_payouts.py::record_payout": (
        "1637cbc352d6aba77ea4c638986684c01f4397e9fbf4ae30430704e2a8aba643",
        "Only call:require_live; peoples_choice.require_live checks capabilities (pinned in DEPENDENCIES); paid_on is explicit caller input."),
    "apps/events/judging/pairwise_projection.py::valid_comparisons": (
        "1e2244c047437a2c43e67b619349825ed25ede6d8f13a942bab42907e69e6c5a",
        "Only temporal-comparison is the local name now (a comparison's current snapshot row, not a clock); replay order is sequence, no calendar work."),
    "apps/events/judging/peoples_choice.py::staff_event": (
        "d7cc721f1b023bee587ba24d800499d530aa5e7c7bf5727fc854552e7cd69d94",
        "Only call:require_live (capability check, pinned in DEPENDENCIES) after the scoped get_event; no clock or window of its own."),
    "apps/events/judging/peoples_choice_votes.py::ballot": (
        "c07743ec3c20909de88f8a7d3650d261d7ac4085fe4453f92ce3023b1c21fed2",
        "Only call:require_live then ballot_projection; the voting window is decided in peoples_choice.state, proven by round11_el_02_census_D04."),
    'apps/integrations/delivery_lease.py::lease_save': ('58dd701a514fecfec67cef609238d5552eb6d769b29075b834be396b89a20094',
        'Only call:now stamps updated_at on a conditional (pk, lease_token) UPDATE; no comparison, window or boundary decision.'),
    'apps/operations/models_report_schedules.py::validate_schedule_filters': ('9e3d9c6de778068b8f63c3099ff0772aacf3e0eba770fd001cb89256f417b55e',
        'Only name:schedule; validates a dict shape without reading a clock, comparing dates or querying rows.'),
    'apps/operations/org_report_fg.py::combine_retention': ('4d8a583032f4923e753aeaa9500540804a88d7ed3154f14babffe0c09eaa386f',
        'Only name:retention; combines supplied cohort counts, not a retention clock or expiry window.'),
    'apps/bookings/reminders.py::normalize_booking_claim': ('fc9024afce79fa3fb64f9286781a92b6e7ed9184c5d73d25adc99dd62c5609cd',
        'Only temporal-comparison is schedule.subject != occurrence_subject(row.pk, row.starts_at), a string identity of the row own start; no clock, window or day arithmetic in this body.'),
    'apps/payments/services_refund_partial.py::add_due_share': ('cc93d7698eed0dc30c727f4e13b0dd5f8576b75942592bcc150412cbacad98cf',
        'Only name signal; grows a refund case by an amount capped at the refundable balance, reading no clock, date or window in this body.'),
    'apps/payments/event_payouts/purge.py::preserve_no_liability_locked': ('e80273b670952c830011d7726e2b291bd2ecdd513e8d5c950257cd29ca23348c',
        'Only temporal-comparison is is-not-None presence checks of stamped columns (terminal_financial_at, expires_at) before an audit write; no clock or window is read.'),
    'apps/payments/capture_flags.py::_open_flag_case': ('88b034e7b16d9ee5c2518afabeb98c59d43e5b4c161110151725536b7a579365',
        'The temporal-comparison signal comes from testing capture metadata and refund balances. The body does not read a clock or window.'),
    "apps/operations/management/commands/_seed_e2e_discovery.py::seed_discovery": (
        "5f01aa33eaf467364b4765fda31d674138cf6aa1fdf4ec04437c0980698eb082",
        "E2E fixture seed: stamps email_verified_at with the clock and schedules one demo event 7 elapsed days ahead (lines 15-26); no comparison, window or boundary decision."),
    "apps/operations/management/commands/_seed_e2e_discovery.py::seed_machine_journey": (
        "3368fad67e0072e5ae1ebb7c34dd63a881579810e62b557196af09eed82b88d4",
        "E2E fixture seed: the only comparison is the idempotence guard asking whether the member already holds an active term, a HALF-OPEN instant check (starts_at <= now < ends_at, line 87) against the seeder's own clock; it is not product-reachable (the seed_e2e management command only, never a request or Beat path), so no scenario boundary is proven and it is not a stored-instant rule of the product."),
    "apps/operations/management/commands/_showcase_community.py::seed_bookings": (
        "72926ae776b967884e7c6bbb0b4c33455f81dced06c0107e598df32d61fdeb2d",
        "Showcase seed: demo bookings sit at fixed hour and day offsets from the next whole hour after now (lines 64-74); fixture offsets only, no comparison or window."),
    "apps/operations/management/commands/_showcase_events.py::_event": (
        "ae05f1dc13b68786211d8d7cc586a0750febb85331b00e0055701a63558a877e",
        "Showcase seed: places one demo event `days` ahead at 18:00 with a 2-hour length (lines 19-22); fixture offsets only, no comparison or window."),
    "apps/operations/management/commands/_showcase_finance.py::seed_finance": (
        "c77ba06a772497b9b0d746dfdda8ed4436e8dd470cb05e82bd93fc9d7b0c4003",
        "Showcase seed: ledger entry dates are the space's local today minus fixed day counts (lines 25-36); fixture offsets only, no comparison or window."),
    "apps/operations/management/commands/_showcase_hackathon.py::seed_hackathon": (
        "4c66efb8542e4856e01d7f5c54130a2ba39f32e579bcb231d603306a4ecd11aa",
        "Showcase seed: the demo hackathon starts 20 hours before and ends 7 days after now (lines 76-79); fixture offsets only, no comparison or window."),
    "apps/operations/management/commands/_showcase_l16.py::seed_l16": (
        "6cbb93727f7b03fb7162d442cb5d218381322270840773546de7a344783dfab6",
        "Showcase seed: the demo maintenance schedule is next due the local today plus 3 days (line 54); one fixture offset, no comparison or window."),
    "apps/operations/management/commands/_showcase_l18.py::seed_donations": (
        "69404fe1192825f42c446647748964137d105411a93a9d9c972b4e68c05f3025",
        "Showcase seed: tax-exemption validity dates, received_at and due_on are fixed offsets from today and now (lines 28-52); fixture offsets only, no comparison or window."),
    "apps/operations/management/commands/_showcase_l21a.py::seed_participation": (
        "2c764ee4fa49e96fe5ba75b499ce56995442a1ddcf96f96150c119a9e91c7388",
        "Showcase seed: the demo event starts 30 days ahead at 10:00 for one day (lines 37-40); fixture offsets only, no comparison or window."),
    "apps/operations/management/commands/_showcase_l23.py::seed_l23": (
        "5fb1b16cb09ee099d09a2adbebb84304d71c32b4ea3cb7fdc4bf5bed650cef5b",
        "Showcase seed: demo machine sessions start at fixed day offsets before now at 15:00 and stop at fixed minute offsets (lines 30-40); fixture offsets only, no comparison or window."),
    "apps/operations/management/commands/_showcase_l6.py::seed_ticketing": (
        "ef9d7f5e3fcb6dff75f44887ede03030b13ecafb97680a170741ebfde8bc79b1",
        "Showcase seed: the demo ticketed event starts 16 days ahead at 18:00 for four hours (lines 27-30); fixture offsets only, no comparison or window."),
    "apps/operations/management/commands/_showcase_machines.py::_maintenance": (
        "17c362f835c1c52fad17448796adeaf4b3c967e98d50ea4230365e4b380f3478",
        "Showcase seed: the demo maintenance schedules fall due 4 and 1 local days in the past (lines 129-136); fixture offsets only, no comparison or window."),
    "apps/operations/management/commands/_showcase_people.py::member_account": (
        "c11f49ce378f3347eac1951d67ff63ab60e43b188da7b7809533597d5c13d4f0",
        "Showcase seed: stamps email_verified_at with the clock when it is unset (line 56); a recorded instant that is never compared."),
    "apps/operations/management/commands/_showcase_peoples_choice.py::seed_peoples_choice": (
        "07322072ae79171a1ced78add2ce19e45d51b46d1022928980c72a6c0ddf3323",
        "Showcase seed: sets the demo voting close 7 days after now (line 24); the voting window itself is decided in peoples_choice.state, proven by round11_el_02_census_D04."),
    "apps/operations/management/commands/_showcase_requests.py::RequestSeeder.run": (
        "3ee7782b27e14a0c2f7a36158c3afae248b5fbc3bf0575e765768643bef01424",
        "Showcase seed: demo return-due dates are set 3 days before and 5 days after now (lines 38 and 50); the overdue decision belongs to the workflow, not to the seeder."),
    "apps/operations/cloud_quotas/bucket_migration.py::_assert_no_application_references": (
        "1ecfc65eec4ec8ec4a126d8059bddc3966b473391fe69e7cf51d5c96605974cb",
        "Only temporal-looking signal is the byte column expired_size_bytes (>= 0) of an already expired asset row (line 131); no clock, date or window is read anywhere in the body."),
    "apps/accounts/admin_axes.py::SpaceWorksAccessAttemptAdmin.cleanup_expired_attempts": (
        "d771bc88530e676385fdad18d855d87a7075879b0ca7572008a361db777934e0",
        "Only a name match on cleanup_expired; the admin action sets request.axes_attempt_time = None and delegates to django-axes' AccessAttemptAdmin.cleanup_expired_attempts, which owns the expiry window; no clock, comparison or date arithmetic in this body."),
    "apps/events/ticketing_edit.py::_promote_waitlist": (
        "4db798df39b3b5a47416cd991225a5e1c5d5ab511ad8182f6472d7007fcddfd5",
        "Only call:now, read to hand timezone.now() to services_core._may_promote (pinned in DEPENDENCIES; its registration-window boundary is proven in round11_el_02_census_D04); the rest of the body is a confirmed-seat count against capacity and the approval flag, with no clock comparison of its own."),
    "apps/makerspaces/membership_renewals.py::renewal_prepaid": (
        "45095b9f968aa85755f3bd930312e4fbca221756827d002cc2ae78421a7e4ce9",
        "Only a name match on renewal_covered_at; the body tests that the stored coverage stamp is set or that the renewal payment status is paid/waived; no clock is read and no instant is compared."),
    "apps/payments/event_pass_attribution.py::allocate": (
        "7a6d60d729201ea3fc7d19497e7950e5a12d3de4bcebf5b590960771083db5f2",
        "Only temporal-comparison is money arithmetic (a refund amount against the pinned dues, signs of minor units); no clock, date or window is read (persona-fx-events-r2 F2; arithmetic proven DB-free in tests/events/test_persona_fx_events_r2_money.py)."),
}
# Review citations for exemptions that continue to pass the current-source classifier.
DERIVED_REVERIFICATIONS = {
    "apps/accounts/authentication_device.py::heartbeat_device_grant": "apps/accounts/authentication_device.py:101",
    "apps/admin_api/serializers_notification_destinations.py::NotificationDestinationSerializer.get_signing_secret_grace_until": "apps/admin_api/serializers_notification_destinations.py:75",
    "apps/card_designs/verification.py::check": "apps/card_designs/verification.py:62",
    "apps/events/contributions/crew_workflow.py::_approve_locked": "apps/events/contributions/crew_workflow.py:122",
    "apps/events/contributions/crew_workflow.py::decide": "apps/events/contributions/crew_workflow.py:147",
    "apps/events/orders_checkout.py::_schedule_checkout": "apps/events/orders_checkout.py:76",
    "apps/hardware_requests/handover_workflow.py::set_return_due": "apps/hardware_requests/handover_workflow.py:217",
    "apps/hardware_requests/renewal_workflow.py::require_self_renewal_allowed": "apps/hardware_requests/renewal_workflow.py:38",
    "apps/hardware_requests/renewal_workflow.py::self_renewal_allowed": "apps/hardware_requests/renewal_workflow.py:31",
    "apps/hardware_requests/request_workflow.py::accept_request": "apps/hardware_requests/request_workflow.py:74",
    "apps/hardware_requests/self_checkout_returns.py::return_tool": "apps/hardware_requests/self_checkout_returns.py:26",
    "apps/hosting_requests/notifications.py::schedule_accepted": "apps/hosting_requests/notifications.py:109",
    "apps/hosting_requests/notifications.py::schedule_changes_requested": "apps/hosting_requests/notifications.py:161",
    "apps/hosting_requests/notifications.py::schedule_created": "apps/hosting_requests/notifications.py:128",
    "apps/hosting_requests/notifications.py::schedule_new": "apps/hosting_requests/notifications.py:84",
    "apps/hosting_requests/notifications.py::schedule_rejected": "apps/hosting_requests/notifications.py:146",
    "apps/hosting_requests/notifications.py::schedule_verify": "apps/hosting_requests/notifications.py:65",
    "apps/maintenance/repairs/optin.py::telegram_start": "apps/maintenance/repairs/optin.py:97",
    "apps/makerspaces/account_profile.py::mirror_avatar": "apps/makerspaces/account_profile.py:62",
    "apps/notifications/views.py::NotificationMarkAllReadView.post": "apps/notifications/views.py:158",
    "apps/notifications/views.py::NotificationMarkReadView.post": "apps/notifications/views.py:133",
    "apps/notifications/views_inbox.py::InboxReadAllView.post": "apps/notifications/views_inbox.py:120",
    "apps/notifications/views_inbox.py::InboxReadView.post": "apps/notifications/views_inbox.py:104",
    "apps/operations/notice_wiring.py::notify_warranty_expiring": "apps/operations/notice_wiring.py:112",
    "apps/operations/platform_checks.py::scheduler_check": "apps/operations/platform_checks.py:55",
    "apps/payments/donations/services.py::cancel_gift": "apps/payments/donations/services.py:175",
    "apps/tenant_migration/serializers.py::ImportJobSerializer.get_source_retention_notice": "apps/tenant_migration/serializers.py:169",
    "apps/tenant_migration/serializers.py::MigrationExportJobSerializer.get_source_retention_notice": "apps/tenant_migration/serializers.py:124",
}

DEPENDENCIES = {
    "apps/events/judging/peoples_choice.py::require_live":
        "d9ff28e8a9af10a2b98f025714e941ef19d22081c6131857a27fa6571af7776e",
    "apps/events/services_core.py::_may_promote":
        "58705b9d782803612197425d5d32371377f5dc61825b8cbf0e366d6c8970d6be",
}

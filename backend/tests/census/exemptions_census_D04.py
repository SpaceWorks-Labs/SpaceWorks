"""Individual, fingerprinted non-temporal candidates; never blanket exclusions."""

# The two payout functions' only temporal scanner signal is call:require_live. That
# helper admits programme/gallery capabilities; it does not read a clock or a
# window. Caller fingerprints and the helper dependency are independently pinned.
# The two report helpers below have only a name match, with no temporal work.
EXEMPTIONS = {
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
    'apps/makerspaces/limits_check.py::check_quota': ('a77956f467f991e8d545a18399b67b7820c1dff60318444560291a1a6df9a41e',
        'Only name matches on the quota keys (events_monthly, bookings_monthly); no clock is read here, the monthly window lives in check_space_quota / check_monthly (month_start is proven in quota_cases_census_D04) (round 32 lane B).'),
    'apps/admin_api/cloud_work.py::chunk': ('56d6973036f1775e9da17d3179b4d8cebd95857a4292f3a0113e6baec835ee1f',
        'Only call:now stamps completed_at (failed branch and last page); no comparison, window or boundary decision in this body, the chunk budget is context.check() (round 32 lane B).'),
    'apps/makerspaces/tasks.py::refresh_github_contributions_task': ('590214c20c2aec5a7b34e5743e367bcc2c870398e0c70b75c6ed1d753345f35c',
        'Only call:shared_task (decorator); the body names no clock, the sync window is decided by github_contributions.due_for_sync (its own census operation) (round 32 lane B).'),
    'apps/makerspaces/tasks.py::verify_github_ownership_task': ('9b779a8d892213e4875c97b1e5fee1ba0b56f76907b1891ea14194a7ba567395',
        'Only call:shared_task; selects one profile, delegates to verify_ownership / refresh_calendar and invalidates a cache; no clock, comparison or window in this body (round 32 lane B).'),
    'apps/makerspaces/tasks_membership.py::run_membership_renewals_task': ('bb897c10ac240412d0b9f44da5ada611c935683658a0ee89fedab07d8499532f',
        'Only call:shared_task and name matches; the body is a sequence of sweep callees (run_membership_renewals, guest-pass, application-file, freeze sweeps ...) that each own their clock; none is read here (round 32 lane B).'),
    'apps/admin_api/tasks.py::process_bulk_import_job':('10fc67050f6f8aa60903a7b13b012cfd1da931bf1e459a4d86867d990273f3c3',
        'Only call:now stamps completed_at on the failure path (plus the shared_task decorator); no comparison, window or boundary decision (round 32 lane B).'),
    "apps/events/judging/peoples_choice_payouts.py::payable": (
        "12ff3fcc12359305597e5451f99546149533275bd1fccf3db55fab50f46624e9",
        "Only call:require_live; peoples_choice.require_live checks programme/gallery capabilities, not time (pinned in DEPENDENCIES); the added admit_finance_read is a money-authority admission, not a clock or window."),
    "apps/events/judging/peoples_choice_payouts.py::record_payout": (
        "a96317ce2e220c174c1bf7bcaf3eeb5bdae7ae8d11478bfaf6d94bca69508bd5",
        "Only call:require_live; peoples_choice.require_live checks capabilities (pinned in DEPENDENCIES); paid_on is explicit caller input."),
    "apps/events/judging/pairwise_projection.py::valid_comparisons": (
        "1e2244c047437a2c43e67b619349825ed25ede6d8f13a942bab42907e69e6c5a",
        "Only temporal-comparison is the local name now (a comparison's current snapshot row, not a clock); replay order is sequence, no calendar work."),
    "apps/events/judging/peoples_choice.py::staff_event": (
        "d7cc721f1b023bee587ba24d800499d530aa5e7c7bf5727fc854552e7cd69d94",
        "Only call:require_live (capability check, pinned in DEPENDENCIES) after the scoped get_event; no clock or window of its own."),
    "apps/events/judging/peoples_choice_votes.py::ballot": (
        "9491088299d560d0ab67ceed341f8505ee97845a4b6bbbe63cbe32a42a5a2ac8",
        "Only call:require_live then ballot_projection; the voting window is decided in peoples_choice.state, proven by round11_el_02_census_D04."),
    "apps/events/submissions/entry_fees.py::on_reinstated": (
        "a62890f4605c561df807c25b55034da95bfa2f49880e6ac5b9f09f3e2b448816",
        "Only temporal-comparison is the callee NAME void_reversed_due_case compared to None; no clock, window or date is read (refund balance and case status only)."),
    'apps/integrations/delivery_lease.py::lease_save': ('8fcebdaa415ed6e0e58b0d15c3672ba97b5534fff737427fde695f350a48ad21',
        'Only call:now stamps updated_at on a conditional (pk, lease_token) UPDATE; no comparison, window or boundary decision.'),
    'apps/operations/models_report_schedules.py::validate_schedule_filters': ('f99aa7ee8ae11c7c45dbddc66ac924153ad2a84f6cebf54ba713c9460ac1e09c',
        'Only name:schedule; validates a dict shape without reading a clock, comparing dates or querying rows.'),
    'apps/operations/org_report_fg.py::combine_retention': ('cacb9bbd85895b7c6aeb1fda36f8a13799f417e49d34957ca5e8a97f63d126dc',
        'Only name:retention; combines supplied cohort counts, not a retention clock or expiry window.'),
    'apps/bookings/reminders.py::normalize_booking_claim': ('93f67985f6427631208bca98ed23c5f309ed6b53a76c30e6ee77023583227855',
        'Only temporal-comparison is schedule.subject != occurrence_subject(row.pk, row.starts_at), a string identity of the row own start; no clock, window or day arithmetic in this body.'),
    'apps/payments/services_refund_partial.py::add_due_share': ('fcaa8678ad3ebaab73d453a9ae5989ab9f03a604dcb52922a116f998043f86db',
        'Only name signal; grows a refund case by an amount capped at the refundable balance, reading no clock, date or window in this body.'),
    'apps/payments/event_payouts/purge.py::preserve_no_liability_locked': ('e80273b670952c830011d7726e2b291bd2ecdd513e8d5c950257cd29ca23348c',
        'Only temporal-comparison is is-not-None presence checks of stamped columns (terminal_financial_at, expires_at) before an audit write; no clock or window is read.'),
    'apps/payments/capture_flags.py::_open_flag_case': ('23ac322aa5dbf524263af057613186e089f4415dd13e0344b4b54572bd368fb5',
        'Only temporal-comparison is captured_amount > payment.amount and due <= 0, money amount comparisons; no clock, date or window is read.'),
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
        "24c09afc833e5d824b7e3bd0e457a22a4e3a44e0ccb77567cf4930e0337f0e34",
        "Showcase seed: the demo maintenance schedule is next due the local today plus 3 days (line 54); one fixture offset, no comparison or window."),
    "apps/operations/management/commands/_showcase_l18.py::seed_donations": (
        "9f391c8f571d69a5531e439aefbfa0f10c84d90b5769a8806e43bbc0be3e792c",
        "Showcase seed: tax-exemption validity dates, received_at and due_on are fixed offsets from today and now (lines 28-52); fixture offsets only, no comparison or window."),
    "apps/operations/management/commands/_showcase_l21a.py::seed_participation": (
        "3737626b27f42b00b0d9cf6679eb5d46f9c207f75c8ce34e0808f3f685f7dac4",
        "Showcase seed: the demo event starts 30 days ahead at 10:00 for one day (lines 37-40); fixture offsets only, no comparison or window."),
    "apps/operations/management/commands/_showcase_l23.py::seed_l23": (
        "63de87d4be137497c918a2582c4b39312d0f29af113ecc85fc7979b351bd3852",
        "Showcase seed: demo machine sessions start at fixed day offsets before now at 15:00 and stop at fixed minute offsets (lines 30-40); fixture offsets only, no comparison or window."),
    "apps/operations/management/commands/_showcase_l6.py::seed_ticketing": (
        "fb91a4f63822a054913a118d2143ed60c4094a093ddbc89daaba058806d334d9",
        "Showcase seed: the demo ticketed event starts 16 days ahead at 18:00 for four hours (lines 27-30); fixture offsets only, no comparison or window."),
    "apps/operations/management/commands/_showcase_machines.py::_maintenance": (
        "17c362f835c1c52fad17448796adeaf4b3c967e98d50ea4230365e4b380f3478",
        "Showcase seed: the demo maintenance schedules fall due 4 and 1 local days in the past (lines 129-136); fixture offsets only, no comparison or window."),
    "apps/operations/management/commands/_showcase_people.py::member_account": (
        "ac5c881cecc9773f07805b8a0ae3f231d6a3d266885af5d4244d6c763443eb24",
        "Showcase seed: stamps email_verified_at with the clock when it is unset (line 56); a recorded instant that is never compared."),
    "apps/operations/management/commands/_showcase_peoples_choice.py::seed_peoples_choice": (
        "4b28391f3a6cf3f6b634e214bca0342d95fff609ae624f0a8a77d1a84787787e",
        "Showcase seed: sets the demo voting close 7 days after now (line 24); the voting window itself is decided in peoples_choice.state, proven by round11_el_02_census_D04."),
    "apps/operations/management/commands/_showcase_requests.py::RequestSeeder.run": (
        "55ff94c11ed89cc3c1c1245c6a94ab305bc5218a0dda9fcc08b74943533ae827",
        "Showcase seed: demo return-due dates are set 3 days before and 5 days after now (lines 38 and 50); the overdue decision belongs to the workflow, not to the seeder."),
    "apps/operations/cloud_quotas/bucket_migration.py::_assert_no_application_references": (
        "1ecfc65eec4ec8ec4a126d8059bddc3966b473391fe69e7cf51d5c96605974cb",
        "Only temporal-looking signal is the byte column expired_size_bytes (>= 0) of an already expired asset row (line 131); no clock, date or window is read anywhere in the body."),
    "apps/accounts/admin_axes.py::SpaceWorksAccessAttemptAdmin.cleanup_expired_attempts": (
        "d771bc88530e676385fdad18d855d87a7075879b0ca7572008a361db777934e0",
        "Only a name match on cleanup_expired; the admin action sets request.axes_attempt_time = None and delegates to django-axes' AccessAttemptAdmin.cleanup_expired_attempts, which owns the expiry window; no clock, comparison or date arithmetic in this body."),
    "apps/events/ticketing_edit.py::_promote_waitlist": (
        "ec91f8175e7a827617ae707f909cc2253faeeffa8d8d90fb621061c2f2ddb8a1",
        "Only call:now, read to hand timezone.now() to services_core._may_promote (pinned in DEPENDENCIES; its registration-window boundary is proven in round11_el_02_census_D04); the rest of the body is a confirmed-seat count against capacity and the approval flag, with no clock comparison of its own."),
    "apps/groupings/smart_services.py::_refuse_if_a_plan_renews_by_it": (
        "851c268387eb608c21a2a7d19e7e699060314bc09d59c463905dceda8bdc729f",
        "Only a name match on archived_at__isnull; the body lists live (unarchived) plans naming the group and raises SmartGroupInUse; no clock, window or date is read."),
    "apps/makerspaces/membership_renewals.py::renewal_prepaid": (
        "f1ba61b867931d6c5c863fe5587e2f59288478b055f11e8a4de392762f6eb41b",
        "Only a name match on renewal_covered_at; the body tests that the stored coverage stamp is set or that the renewal payment status is paid/waived; no clock is read and no instant is compared."),
    "apps/makerspaces/minors.py::_revoke_for_new_guardian": (
        "601351c7ee1c60c0db2519f65c2c8b7b637f9b8e7b94e49d3a0a94df999e72f6",
        "Only call:now stamps revoked_at on the live consents; which consents are revoked is decided by guardian identity (user id or name), not by any comparison, window or boundary on time."),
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
        "2573c38576d1bedc063d744429d23819c3fc74e11749b5ed91b0d9c4a390cff7",
}

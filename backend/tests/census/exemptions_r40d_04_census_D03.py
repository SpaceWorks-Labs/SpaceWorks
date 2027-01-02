"""Reviewed D03 reasons for writes new on 31 December (part 4): each names what stops two callers."""

EXEMPTIONS = {
    'apps/integrations/messaging/correlation.py::claim_canonical_probe::create#1': (
        'a91a4340f339af89374cb157178704de8d69f6c72068771cbe772bddd335273e',
        "The caller holds the sender advisory lock, so the recipient's correlation row cannot be found absent by two claims at once.",
    ),
    'apps/integrations/messaging/locks.py::advisory_lock::execute#1': (
        '4bf1e5e870679701607ddbddcb485d63dba7b073de560eb1d39976af9983539b',
        'Not a write: it takes the transaction advisory lock that the messaging writers serialize on.',
    ),
    'apps/integrations/messaging/senders.py::reserve_sender::save#2': (
        '53b82d3600772439d787c72c83278d6f9809ae052e991f795418307aeabb6644',
        'Space lock and the messaging-settings advisory lock, then the identity row; ownership and the 14 day overlap are checked under them.',
    ),
    'apps/integrations/notification_configuration.py::configure::get_or_create#1': (
        '1df540dfaf1146bb3857732d8acc4b365617250e76b6443a5a6382ec6553d65a',
        "Space lock, the settings advisory lock and the space's channel rows locked before the writer check and the get_or_create.",
    ),
    'apps/integrations/notification_delivery_claim.py::finish_skipped::update#1': (
        '70d274e202d6af3b8d664d7509d52778b4790edc8363b7ebf783ddf5a3de84ae',
        'The delivery envelopes are locked and one UPDATE filtered on not-yet-successful (and the claim attempt) marks them skipped.',
    ),
    'apps/integrations/notification_ingress.py::_journal::get_or_create#1': (
        '2b9f43daab5e6c44eb62c57721a80b6ef92bcb7d84803b1a37b2b3103516c9cb',
        'get_or_create on the unique dedupe key inside the protection-scope lock; the receipt is then selected FOR UPDATE and a changed tenant rolls back.',
    ),
    'apps/integrations/notification_ingress.py::_protect_locked::save#1': (
        'bf32e54675c3fd01b4540f99029e87996700812ca04fe9d8c25699cb02c6c88a',
        'Called with the receipt FOR UPDATE by _journal; protection_applied returns early and is set under the same lock.',
    ),
    'apps/integrations/notification_privacy.py::prepare_channel_purge::save#1': (
        '7cdd9be76ff06353d7008553f562da0310ce5b9dfe5c78e79c86ef8f4c78d3a8',
        'Purge preparation under the held source gate: it writes fixed disabled values to each configuration of the channel.',
    ),
    'apps/integrations/notification_privacy.py::prepare_channel_purge::save#2': (
        '7cdd9be76ff06353d7008553f562da0310ce5b9dfe5c78e79c86ef8f4c78d3a8',
        'Purge step that detaches each retired sender from the space being removed; the values written are fixed.',
    ),
    'apps/integrations/notification_slack_oauth.py::save_install::save#1': (
        'd4f1c0a1b692f7f0bd1c44ef5d57459ca9dae3416314aa330e79d4c0e68920c0',
        'Tenant write, PII fence and the configuration FOR UPDATE; the writer permission and the generation are checked again before the install is stored.',
    ),
    'apps/integrations/notification_wa_meta_templates.py::sync_templates::save#1': (
        '49f601c6c763e9ce6ae6d12b53f06ec492d79e03d84ba9030f7b66d89633dff3',
        'The configuration row FOR UPDATE after the space admission; generation and provider are compared again before provider-derived approval values are stored on its locked templates.',
    ),
    'apps/integrations/notify_legs.py::_mark_leg::save#1': (
        '66832bd45bdd97ff4f4093050e5b142311c332688c1f60c2d201dd9c7a9f7d2a',
        'Each caller first takes the envelope through _lock_leg in the same transaction; the done-leg list is re-read and merged on that locked shell.',
    ),
    'apps/integrations/org_sender.py::update_sender::save#1': (
        '656d7e2bb67748aa834f06707947fd75743731144c663f596a415e2bc8a9e970',
        'The organization row FOR UPDATE and the governance membership lock come before get_or_create, so two profile edits serialize.',
    ),
    'apps/integrations/reminder_routing.py::supersede_unclaimed_fallback::save#1': (
        '1f095e7d70c5be117f1546f7feb575b60b91c72077153255d3c21b28820eaf2b',
        'Callers hold the envelope and delivery locks; only an unclaimed retrying row passes the state tests above the save.',
    ),
    'apps/integrations/reminder_views.py::save::save#1': (
        '3560b2041552494809ff31103c40abd213bcedd95e3183b9c0475d149408b0e6',
        'The routing row is locked by select_for_update before get_or_create compares and saves it; a first write rides the one-per-space unique row.',
    ),
    'apps/integrations/stale_pending.py::close::save#1': (
        '62aa213f9e82e638c179ddd9050a64511f962c024046b2b39abd3fe2a0233192',
        '_locked takes the log FOR UPDATE and returns nothing if it is no longer stale pending; the lease token is replaced under it.',
    ),
    'apps/integrations/views_push.py::_retire::update#1': (
        '92016e3a1f2ad1ec073c9e23e26ee20029855b66846574712cd03d34adbb7cae',
        'Sets every unfinished attempt of the retired device to fixed skipped values in one UPDATE filtered on status.',
    ),
    'apps/integrations/views_push.py::_retire::update#2': (
        '92016e3a1f2ad1ec073c9e23e26ee20029855b66846574712cd03d34adbb7cae',
        'One UPDATE filtered on not-terminal status writes fixed canceled values for the retired device.',
    ),
    'apps/integrations/views_push.py::_retire::update#3': (
        '92016e3a1f2ad1ec073c9e23e26ee20029855b66846574712cd03d34adbb7cae',
        'Fixed retryable=False on the failed rows of the same retired device; repeating it changes nothing.',
    ),
    'apps/devices/adapter_notifications.py::notify_power_off_failed::create#1': (
        '87c3d4bb23f8898fd7c1d88c91d6b0f26786f2d40e2909e7eb05918407e2b477',
        'The unique operation id of the event makes a second pass fail with IntegrityError, which is caught; the event and its notice commit together.',
    ),
    'apps/devices/report_replay.py::integration_ack_fields::update#1': (
        '346fd6e9b28c53640964e22832a093263ae568770ca84a1d903087d92c17a0fa',
        'Not a database write: data is a plain dictionary of job fields built for the acknowledgement.',
    ),
    'apps/devices/report_replay.py::integration_ack_fields::update#2': (
        '346fd6e9b28c53640964e22832a093263ae568770ca84a1d903087d92c17a0fa',
        'Not a database write: clears keys in that same dictionary.',
    ),
    'apps/devices/services_adapter_commands.py::_release_expired::update#1': (
        'cd3aca63d2f55f66d625cea837bee147de08ccb978e9e8addfd809ae3f6a4e49',
        'Called with the device locked; expiring commands are selected FOR UPDATE and each UPDATE stays inside that filtered set.',
    ),
    'apps/devices/services_adapter_commands.py::lease::save#1': (
        'd89e590973403f6d835ab993906ec21a909f4da67bfe516d5fee656f66ec6a92',
        'The adapter device row is locked for the whole lease, so two polls cannot lease the same queued command.',
    ),
    'apps/devices/services_adapter_commands.py::_fail_delivery::save#1': (
        '7637b8765b6cd828092cdd516cff7fc17f1f3c27a10d58e2078dda951e49878f',
        'Reached only from lease under the device lock, on the command that call just picked.',
    ),
    'apps/devices/services_adapter_media.py::viewer_talk::save#1': (
        '698dbd47ba07edf8f2806945b7027f2db17bfe59fe630d1de70793a09690954b',
        'viewer_watch takes the watch FOR UPDATE; live state and the press limit are checked on it before the counter is raised.',
    ),
    'apps/devices/services_adapter_recording.py::_purge_recording::update#1': (
        'b5cc8dbb6688ac2dd68436cafa03d8efd227c993344f41936066060747e254eb',
        'The object operation lock and the space lock, then an UPDATE filtered on still due with the same recording key; only the winner releases quota.',
    ),
    'apps/devices/services_adapter_status.py::ingest_events::save#1': (
        '64bad0a27023e3b27700ec34e8abb8d562a26366aaf8a43a102883b3c7480fb5',
        "The device row is locked and the event's unique constraint (adapter_event_once) turns a concurrent repeat into the replayed result.",
    ),
    'apps/devices/services_adapter_webhook.py::rotate::save#1': (
        '4edb16d8e8eff20eec3987d7e70a9a5d06ff89a2d51d1a79d4b221223d9d2f83',
        'The webhook row is locked through lock_audited_rows before its secret version is raised.',
    ),
    'apps/devices/services_adapter_webhook.py::disable::update#1': (
        '3a418162927dff65f9c61605ea55ecb79570159ec9fbcf724c22f0559df435d0',
        'A single UPDATE filtered on enabled=True under the space lock; only the call that changed a row audits.',
    ),
    'apps/devices/services_adapter_webhook.py::_fail::save#1': (
        'a3d8c8cee3aadc250f8499da076e8eeb2711a341cc5d9a33fd567f267396c1a4',
        'Both callers hold the delivery row and the webhook FOR UPDATE, so attempts and consecutive failures are counted once.',
    ),
    'apps/devices/services_adapter_webhook.py::_claim::save#1': (
        '4fa134ca212930f8f6a4faa9ee05281c254018820c23f2e1f7fbedde55752e24',
        '_lock_delivery then the webhook and device FOR UPDATE; the row must still be PENDING and due, and the lease is written before the send.',
    ),
    'apps/devices/services_adapter_webhook.py::_record::save#1': (
        'ed4e13a3dab1ec351f17a9f768d8c6fe3e1de6e2afcda5e2645f9c2ff65cb27c',
        'The delivery is taken again under lock and must still be PENDING; a second response for it returns skipped.',
    ),
    'apps/devices/services_integration_reports.py::_attach_admitted::create#1': (
        '58af09ce9ec8b349f5b2fe2a1ab437b6aa55b525069a932e66ab0dd13adc4e67',
        'The unique constraints printer_external_job_once and printer_live_request_once roll this command back and replay the existing run.',
    ),
    'apps/devices/services_integration_reports.py::_attach_admitted::create#2': (
        '58af09ce9ec8b349f5b2fe2a1ab437b6aa55b525069a932e66ab0dd13adc4e67',
        'Inserted in the same savepoint; those two constraints let only one job per run identity and per live request commit.',
    ),
    'apps/machines/job_sweeps.py::_remind_pickup::update#1': (
        'e23ea3107fc839ef2d8ed58c17d12db7789f857c445f8de3dd7a9f53123c673c',
        'A compare-and-set UPDATE (status completed and reminders sent below the stage) claims the reminder; only the changed row notifies.',
    ),
    'apps/machines/service_public_queue.py::enable_public_queue::get_or_create#1': (
        '1ce189525403db3e832ea94d00caab3c3e92e40b9e45e9e072eeb1652c2c4bc9',
        'require_module_locked holds the space and the queue query is FOR NO KEY UPDATE before get_or_create of the one public queue.',
    ),
    'apps/machines/service_public_queue.py::enable_public_queue::save#1': (
        '1ce189525403db3e832ea94d00caab3c3e92e40b9e45e9e072eeb1652c2c4bc9',
        'The queue row just selected under that lock is toggled only when its active flag differs.',
    ),
    'apps/machines/service_storage.py::create_staged_file::save#1': (
        '46c77fc1f8aa002c7ac1ffb1e3f3e918387dee32d6ffe7e81dbe9c80f191ca94',
        'Inserts a new file row under a freshly generated object key inside the space lock; no earlier row is compared for this write.',
    ),
    'apps/bookings/services_clone.py::_create::save#1': (
        '204d0156cab6af51add47068ea559c1ac73b797756891199d97c3ef3b1f7d1c5',
        'Run under the source-space lock after the clone key was looked up there, so one request key makes one copy.',
    ),
    'apps/bookings/services_rules.py::update_booking_rules::save#1': (
        '855e3639d1617b9dc10401906c60c2f170cb72996531d8188ab2ffaf54200d0a',
        '_locked_space holds the space and the bookable space row; activity and the merged rule limits are checked on the locked values.',
    ),
    'apps/bookings/services_spaces.py::update_space::save#1': (
        '19ef8a0e69badb906792b0b2d320280e7304faebb7da4c82062144afb4aae59e',
        'The bookable space is FOR UPDATE under the space lock; staleness, live bookings and permissions are checked on it.',
    ),
    'apps/bookings/services_spaces.py::deactivate_space::save#1': (
        '3c0bd7cb727bf06361c55c9d1dacfea2d9f5b5c912c165f1b2f2c6ede30eb1e7',
        'Same row lock: already inactive or with live bookings is refused before the flag is cleared.',
    ),
    'apps/bookings/services_spaces.py::reactivate_space::save#1': (
        'f2e903bebf7777833086941e26abd1ba6ee0cd86662d6fb0e90356e7c0d85726',
        '_locked_space plus the quota check under it; an already active space is refused before the flag is set.',
    ),
    'apps/bookings/views_admin_booking_create.py::StaffBookingCreateMixin._create::update#1': (
        'cf53b425ac9856f172502f7434d27b86b94ff396bcd97bda2bbfa38e56a97bfc',
        "Not a database write: adds the submission and event id to the request's values dictionary.",
    ),
    'apps/presence/anthias_sync.py::_create::create#1': (
        'ba9c55f679207657d943f9267abee044e01fca4ea05b86393da5084babebef66',
        'Not a database write: client.update is an HTTP call to the screen player.',
    ),
    'apps/presence/anthias_sync.py::_record::save#1': (
        'acfcffa5e0969523ba6295a43762e17f42ee945433286d7d93cb073b261af644',
        'sync_player holds the per-player claim for the whole run and links are unique per player and display.',
    ),
    'apps/presence/display_provision.py::provision::save#1': (
        'b4c413115546dfb931f1ea486b0471b30810e15d65ab778f57525fe6dc6a57f2',
        'Space row FOR NO KEY UPDATE; the idempotency key lookup and quota check come before the new screen is saved.',
    ),
    'apps/presence/privacy.py::update_preference::save#1': (
        'be922ef903e0bd82d84dd1046be7e29bc7da21f7d9662872850db0c4726e7a2f',
        '_lock_account holds the space and account rows before the preference is read, created or changed.',
    ),
    'apps/presence/privacy.py::update_screen_privacy::save#1': (
        'e8b9d14c7fc3e50af2edcddcabc8227b3319493a35f53bf0b987c8023b301ffd',
        'Same space and account locks; an unchanged value returns before saving.',
    ),
    'apps/presence/services_claim.py::end_sessions_for_membership::save#1': (
        'f7901c168df3bc1d18e92af5717da2f7ac100be4dc970964fefa95266a0b3036',
        'The open sessions are selected FOR UPDATE, so each is ended once.',
    ),
    'apps/presence/tasks.py::_expire_row::save#1': (
        '58ee649c46883b58447c225331332e711c073cb623e462959e26ac9dadd41433',
        'The caller holds the space row and the sessions FOR UPDATE with skip_locked; ended_at and the reminder stamp are tested on those rows.',
    ),
}

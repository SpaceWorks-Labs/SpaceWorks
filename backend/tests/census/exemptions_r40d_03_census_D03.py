"""Reviewed D03 reasons for writes new on 31 December (part 3): each names what stops two callers."""

EXEMPTIONS = {
    'apps/events/hackathons/admission_promotion.py::offer_group_locked::create#1': (
        'd046455af936d81d4532cc1094c8a414b18c9ff857d1a8161ad43b53634f136d',
        'Under the event lock of the calling command: the active-draft and remaining-places checks and this batch insert cannot interleave with another offer.',
    ),
    'apps/events/hackathons/admission_promotion.py::offer_group_locked::create#2': (
        'd046455af936d81d4532cc1094c8a414b18c9ff857d1a8161ad43b53634f136d',
        "The decision is inserted in the same savepoint after the active_draft check, under the caller's event lock.",
    ),
    'apps/events/hackathons/admission_promotion.py::offer_group_locked::save#1': (
        'd046455af936d81d4532cc1094c8a414b18c9ff857d1a8161ad43b53634f136d',
        'Commits the batch this call created two statements earlier inside the same savepoint.',
    ),
    'apps/events/hackathons/admission_promotion.py::promote_locked::save#1': (
        '5faa66640dc0188597b12e3011a0c13bed25aa79082cfa03b9ddecf1db5ba856',
        'The sweep cursor is one row per event, read and saved while the caller holds the event lock.',
    ),
    'apps/events/hackathons/team_invitations.py::invite::create#1': (
        '08eb52695f7e67f6367f799ca0f68e875350b4bf39ad3f19cc1bfc3edafcb520',
        'The hackathon command locks the event, the team is FOR UPDATE, and leader, forming state and version are checked before the invite is made.',
    ),
    'apps/events/hackathons/team_moderation.py::move_member::update#1': (
        '43a321faa284db0c963da9158d80b0634720116fcc978b32775c58d0ad4c3a32',
        "Both teams are FOR UPDATE under the event lock; size and forming state are read there, then only that member's open rows are declined.",
    ),
    'apps/events/hackathons/team_workflow.py::create_solo_locked::create#1': (
        '96ff2ff0aeb6a3bb74f845d85ed90d5523e6ca99e265654954cb71a12ef5135b',
        "Runs under the caller's event lock; the existing active membership is checked there before the solo team and member are inserted.",
    ),
    'apps/events/id_cards_erasure.py::redact::save#1': (
        '6ac82b2a40addecd22db14686fdf96212a0000fca468a064f08d5dc84032e733',
        "Card erasure writes fixed blanks on the holder's card; running it twice gives the same row.",
    ),
    'apps/events/id_cards_roles.py::set_role::save#1': (
        'd7ecac9d85f08d5270f7c6e4f3a08a867aca6bae55b05fe1fb0527b6f4e8fb93',
        'The event is locked first, then the card FOR UPDATE, and the role and lock flag are compared on that row.',
    ),
    'apps/events/judging/prize_shares.py::_keep_paid_claims::save#1': (
        '50f036e3cd05c0dc113c01fb86516f4ac2d2d88ab5556d058abf792e4c3ffb4b',
        "Reached only from _replace inside the prize-share command's event lock; shares with a payout on record are kept, decided under that lock.",
    ),
    'apps/events/judging/prize_shares.py::_replace::save#1': (
        '899c9b50cd6745bc990dbe55ec5b4d841ed29227f3efa5358e3b225c0f4f9d74',
        'The prize-share command holds the event lock while paid amounts, recorded outcomes and the existing shares are read and the new ones saved.',
    ),
    'apps/events/online_delivery.py::set_online::save#1': (
        'd4ca3d2a1ac72129c5fd0f1438a03234692e67a08ae90fe92803c89a68cbf415',
        'event_write plus lock_event_parent: the delivery columns are compared and the version raised on the locked event row.',
    ),
    'apps/events/orders_codes.py::release_order_uses::save#1': (
        '0352a6d1d7d1bb3b314ab45d129129e8a1dfed90ccf19b60ac8e548053890ad1',
        "Called inside the order's terminal transition, which holds the order; the promo codes are selected FOR UPDATE before their use counts are reduced.",
    ),
    'apps/events/orders_refunds.py::order_of_cancelled_event::save#1': (
        'bc230acca7f2ac01ae7a312f9633a3b8fceb94cd601ec6be71332ec6c9f0533d',
        "run_refund_step's event_write holds the event, then the order is FOR UPDATE; only a PENDING order is closed, so a repeat releases nothing.",
    ),
    'apps/events/programme/commands.py::_execute_fenced.run::execute#1': (
        'd5751200c989b4c27833cf171d151e97c8dd0ccb42ad82e15cf761a0009de0e7',
        "Not a database write: execute is the command's callback, invoked after the version check under the caller's lock.",
    ),
    'apps/events/programme/commands.py::preview_command::create#1': (
        '97fc30e0a90395a47a9d8f9ccb3567f4881a704936c42972007cc19a38e0da20',
        'Inside write_boundary on the event; the receipt for this actor and operation id is looked up under that lock before one is inserted.',
    ),
    'apps/events/programme/commands.py::_command_receipt::create#1': (
        'cecbaf918d3f9fdb9363174b207dd511a543959e360c4efe1d2aa08e80c0e13d',
        'The receipt lookup, the command and the insert run under the event lock held by the caller, so a repeated operation id replays.',
    ),
    'apps/events/services_images.py::update_image::save#1': (
        '0b9d1acfda34e7b6796214a48c0ee056392d9564b736efbf54ca9646333efd60',
        '_editable_event locks the event before the old key, key reuse and storage charge are decided.',
    ),
    'apps/events/services_images.py::remove_image::save#1': (
        '864b8639a2d1d6880e7152d9fafaa908625d117a42ae3754e6f9a6702703a06b',
        '_editable_event locks the event, and an already empty image returns before anything is released.',
    ),
    'apps/events/services_requote.py::requote_registration::save#1': (
        'bc3a6565cf36afd3d25ad95a5b72ce6a1701c0d89a187e0404ff7415114e6c22',
        'event_write; the event and the registration are locked and the absence of any charge is checked before the new quote is stored.',
    ),
    'apps/events/services_series_collaboration.py::invite_collaborators::create#1': (
        'abf7224c35905d86962bd92f21fe7b6b8dcfcb5110c418759a1477194eadd0d8',
        'A write boundary locks every partner space, then the series; the collaborator set is compared again before the difference is inserted.',
    ),
    'apps/events/stage_publication_upgrade.py::backfill_published_revisions::update#1': (
        '2ac164ad716d375e5d96f16cdb80ac461bae026b4b4a63b88d10c784be4f2e3f',
        'Data migration over published forms that have no published revision number; a second run selects none of them.',
    ),
    'apps/events/staged_forms/assignment_workflow.py::reopen_participation_locked::save#1': (
        '38ad656f16eafb6c18998d666046c4a68cd11ab4a292aa8741037c786a8a680d',
        'The caller holds the assignment row lock; the reopening fields and both version counters are raised on that row.',
    ),
    'apps/events/staged_forms/assignment_workflow.py::reopen_participation_locked::get_or_create#1': (
        '38ad656f16eafb6c18998d666046c4a68cd11ab4a292aa8741037c786a8a680d',
        'get_or_create of the one response per assignment, selected FOR UPDATE, under the assignment lock.',
    ),
    'apps/events/staged_forms/assignment_workflow.py::reopen_participation_locked::save#2': (
        '38ad656f16eafb6c18998d666046c4a68cd11ab4a292aa8741037c786a8a680d',
        'Saves the response row just locked by select_for_update, resetting it to draft.',
    ),
    'apps/events/submissions/stage_triage.py::apply_locked::save#2': (
        'bcf3bfde975f94e78d44987a06f33da87217de2a55a709db59b1e6282c7227f3',
        "Documented to run under the event lock; the entry's ineligible and hidden states are checked there before its triage and version change.",
    ),
    'apps/events/volunteer_hours_adapter.py::import_verified_hours::create#1': (
        'f003217c0bcf9ffb99c4660e8d889a1a2cc94fd78cc611f3c765d996003c81bd',
        'The space row is locked for the whole import and the unique source constraint is the backstop: a lost race is skipped.',
    ),
    'apps/events/volunteer_hours_adapter.py::reconcile_imported_hours::save#1': (
        '9d573a0d0564ecce00360aedcdc93d91cb1f758a397eacaad3fb73fee420928b',
        'The pending entry is selected FOR UPDATE by source reference and only a still PENDING one takes the corrected minutes.',
    ),
    'apps/events/volunteer_hours_adapter.py::reconcile_imported_hours::save#2': (
        '9d573a0d0564ecce00360aedcdc93d91cb1f758a397eacaad3fb73fee420928b',
        'Same locked entry: a correction to zero rejects it only while it is pending.',
    ),
    'apps/card_designs/cutouts.py::_claim::save#1': (
        '86d67ed54d1f4e4ef4b3063d28f830e819019776316282e793b2f9228d5e00a0',
        'lock_audited_rows takes the space and the cutout FOR UPDATE; queued or stale-running is checked there, so one worker claims an attempt.',
    ),
    'apps/card_designs/designs.py::_withdraw_pending::save#1': (
        '9ce19b70153fb33c77b803115c9ff4a086e94484ffd412d1d080a7583cda30e5',
        'Both callers hold the design row lock (_locked_editable), which decide() takes as well, so a pending request cannot be approved and withdrawn at once.',
    ),
    'apps/card_designs/designs.py::submit::save#1': (
        'b1cf6c651c1c75d95c6d6cb3623e784a88c38669ecede9baf3ab1e0ba0e49ee8',
        '_locked_editable takes the space then the design row; the pending-approval check and the new request are both under it.',
    ),
    'apps/card_designs/designs.py::decide::save#2': (
        'f91546149c60f7f06e4cf4321e2f38f8abe4c50262a06d808ecda756904c9c1e',
        'Design row locked and the pending request selected FOR UPDATE; a second decision finds nothing pending.',
    ),
    'apps/card_designs/erasure.py::_erase_job_files::save#1': (
        'eb96b8b443ce3e85bdfd93bbf4f4e4c97a93dd88b45b498698642f7a35377fa0',
        "The space lock then the holder's print jobs FOR UPDATE; finished state and file keys are read from those rows before they are cleared.",
    ),
    'apps/card_designs/holders_member.py::redact::save#1': (
        'df0959131ab5367a423e7e13833b407395864c23e2ff36a85fa92239ce80e0aa',
        'Card erasure blanks the member card only when a column still differs; every run writes the same fixed values.',
    ),
    'apps/card_designs/image_adapter/provider.py::save::get_or_create#1': (
        '2022cb35ee77ef93511174b5fb7c464247932847406d5f8e8d3fa3990b308bff',
        "get_or_create runs on the settings row's unique scope key and is followed by select_for_update before anything is compared.",
    ),
    'apps/card_designs/image_adapter/provider.py::test::update#1': (
        '8da92b0e69628b1213abe84f9d53716faf1b414b6ee96c650d1e18e599aed043',
        'One conditional UPDATE filtered on the updated_at seen before the health call, after the space lock: a changed configuration records nothing.',
    ),
    'apps/card_designs/job_split.py::continue_job::update#1': (
        '025c28be0d29603de8f44dcba5840373002aacd4ace08b6d32db431ca76c0018',
        'Runs inside the transaction that finishes the job under its lock; the follow-up job has a unique idempotency key derived from that job.',
    ),
    'apps/card_designs/management/commands/finish_card_reasons.py::finish_card::update#1': (
        '100209c08651cbc926f82e6346b6633130d2386183b0179092a6042b91563619',
        'The PII fence and the card FOR UPDATE; the typed words are read from the locked row and an erased card returns early.',
    ),
    'apps/card_designs/org_default_home.py::_count::update#1': (
        '0dfdd28ce211e508d97558f6903de63a927d3c3a41f7eccc3735fe0ae0860d47',
        'A single UPDATE computing the new byte count from F(storage_bytes_used) with a floor of zero; nothing is read first.',
    ),
    'apps/card_designs/rendering_background.py::_print_sized::save#1': (
        'cbfb7845da469c6109f4c4a72a9f2c07f8bdb64f0dc795fd6f21074447e83eb7',
        'Not a database write: image.save puts a JPEG into an in-memory buffer.',
    ),
    'apps/card_designs/wallet/credential_service.py::save::get_or_create#1': (
        '1abf075db5d2b99a12ff459277ee3128d71ce59b3d4be126ddb9e9b781103c6f',
        'Space lock (serialize), then get_or_create on the unique scope key and select_for_update before credentials are compared.',
    ),
    'apps/card_designs/wallet/push.py::publish::update#1': (
        'b4854642ca63b87a1e85954885cfbed2d32956bf91925b7bfc86e3d07d1c1657',
        "_lock_space holds the pass's space row while the generation is raised with F() and marked outstanding.",
    ),
    'apps/card_designs/wallet/push.py::publish::update#2': (
        'b4854642ca63b87a1e85954885cfbed2d32956bf91925b7bfc86e3d07d1c1657',
        'Same transaction and space lock: every registration of the pass is flagged for push; no prior read decides it.',
    ),
    'apps/card_designs/wallet/push.py::_record::update#1': (
        'd01b9272ad3252d148ea6128d26eed13bafccfd6134516d34cbfcd9fd58d91c6',
        'Space and pass rows are locked and a newer generation returns first, so attempts are counted from the locked pass.',
    ),
    'apps/card_designs/wallet/push.py::_record::update#2': (
        'd01b9272ad3252d148ea6128d26eed13bafccfd6134516d34cbfcd9fd58d91c6',
        'Under the same pass lock, after the generation check: pending devices are cleared only when the retry limit is reached.',
    ),
    'apps/card_designs/wallet/push.py::_record::update#3': (
        'd01b9272ad3252d148ea6128d26eed13bafccfd6134516d34cbfcd9fd58d91c6',
        'Attempt count comes from the pass row selected FOR UPDATE and is written while it is still held.',
    ),
    'apps/card_designs/wallet/push.py::_record::update#4': (
        'd01b9272ad3252d148ea6128d26eed13bafccfd6134516d34cbfcd9fd58d91c6',
        'Successful delivery resets the counters under the pass lock after confirming the generation is still the current one.',
    ),
    'apps/integrations/broadcasts_delivery.py::finished::save#1': (
        '63bcad1ac7f600494d3464965bde4cfe611f5b0147dead123483b93210424f25',
        'The campaign delivery and then the mail log are locked; a status already applied returns before the save.',
    ),
    'apps/integrations/dispatch_channels.py::dispatch_channel.record::create#1': (
        '7245e77f00cefb641eb868f3010d2435e5200f5046fcaec7b0c74439a2ecf2cd',
        'Appends one delivery-log row per send attempt; there is no earlier check for a second caller to pass.',
    ),
    'apps/integrations/mail_providers/reconciliation.py::_release_personal_claim::save#1': (
        'b6d63b113a49ccc6bb142de1b67c8c839ae2386a2af3b37d139e29bf6946878e',
        'reconcile holds the delivery and the cloud reservation FOR UPDATE before it hands the claim back.',
    ),
    'apps/integrations/messaging/consent.py::_grant::create#1': (
        '7554992beb2ac1551494f26f83b89925f3082365f7894283c5a4bc94739233ef',
        'Sender lock, space lock and user FOR UPDATE; the sender, verified phone and endpoint are read again there, and held suppression rows are selected FOR UPDATE before the consent row is added.',
    ),
}

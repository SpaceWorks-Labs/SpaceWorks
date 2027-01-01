"""D03 per-site review, lane A (apps a-l), decision 827: exact key -> (AST fingerprint, site-specific reason)."""
EXEMPTIONS = {
    'apps/events/hackathons/team_lifecycle.py::eligibility_changed_locked::save#3': (
        'babc0eb516486b618c41c3fba7df71969c82c18a512a42119ea76f3648b60101',
        'membership is a child of the HackathonTeam locked select_for_update at team_lifecycle.py:34; runs inside command()/write_boundary, which row-locks the Event (events/services_write_boundary.py:149) and calls lock_domain_parents (hackathons/admission_transactions.py:172,261-271) so every HackathonTeam and HackathonApplicationCohort of the event is locked before any write; the application lock quoted by the generated reason is not what serialises this row'),
    'apps/events/hackathons/team_lifecycle.py::leave::save#1': (
        '96f1f9186b86cfac88de4ce6d4bda21f2350a75ba301765c2fca407c16120897',
        'the function takes select_for_update (team = get_object_or_404(HackathonTeam.objects.select_for_update(), pk=team_id, event=ctx.) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_lifecycle.py::lock::save#1': (
        'c5d8e9191826e4d6e36381aaf6f69c91c43b264dca0ffa7d153f128a47963908',
        'the function takes select_for_update (team = get_object_or_404(HackathonTeam.objects.select_for_update(), event=ctx.event, pk=te) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_lifecycle.py::remove_member::save#1': (
        '19928fc8f2eca1a181654b26c02f9ccddb7c2ff8e1ef8beb64c45c79d2a44c09',
        'the function takes select_for_update (team = get_object_or_404(HackathonTeam.objects.select_for_update(), pk=team_id, event=ctx.) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_lifecycle.py::remove_member::save#2': (
        '19928fc8f2eca1a181654b26c02f9ccddb7c2ff8e1ef8beb64c45c79d2a44c09',
        'the function takes select_for_update (team = get_object_or_404(HackathonTeam.objects.select_for_update(), pk=team_id, event=ctx.) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_lifecycle.py::transfer_leadership::save#1': (
        '909a5f8417e36dcde0ebffa73d26814af4e022d52828a18758c1cfd02444b1bf',
        'the function takes select_for_update (team = get_object_or_404(HackathonTeam.objects.select_for_update(), pk=team_id, event=ctx.) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_moderation.py::delete::save#1': (
        '340b41ad641bc3a75bbaf791a136f241f624f2d143510577b105947e880b5b07',
        'the function takes select_for_update (rows = list(team.memberships.select_for_update().filter(state="active").order_by("pk"))) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_moderation.py::delete::save#2': (
        '340b41ad641bc3a75bbaf791a136f241f624f2d143510577b105947e880b5b07',
        'the function takes select_for_update (rows = list(team.memberships.select_for_update().filter(state="active").order_by("pk"))) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_moderation.py::move_member::save#1': (
        '43a321faa284db0c963da9158d80b0634720116fcc978b32775c58d0ad4c3a32',
        'the function takes select_for_update (target = get_object_or_404(HackathonTeam.objects.select_for_update(), pk=data["to_team_id") before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_moderation.py::move_member::save#2': (
        '43a321faa284db0c963da9158d80b0634720116fcc978b32775c58d0ad4c3a32',
        'the function takes select_for_update (target = get_object_or_404(HackathonTeam.objects.select_for_update(), pk=data["to_team_id") before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_moderation.py::reopen::save#1': (
        '38c8c525eee21d732378b78e41a6a30f6496309673a490692f372efb19e17fcc',
        'the function takes select_for_update (team = get_object_or_404(HackathonTeam.objects.select_for_update(), pk=team_id, event=ctx.) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_moderation.py::restore::save#1': (
        '8ef874119e6e6981c5cce8e374d8965d67a7eb6e7b5fc77d0d9ce8d860ee11b8',
        'the function takes select_for_update (rows = list(team.memberships.select_for_update().filter(state="removed", left_at=team.dele) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_moderation.py::restore::save#2': (
        '8ef874119e6e6981c5cce8e374d8965d67a7eb6e7b5fc77d0d9ce8d860ee11b8',
        'the function takes select_for_update (rows = list(team.memberships.select_for_update().filter(state="removed", left_at=team.dele) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_workflow.py::create_solo_locked::create#2': (
        '96ff2ff0aeb6a3bb74f845d85ed90d5523e6ca99e265654954cb71a12ef5135b',
        'call-chain proof: every caller path ends inside a lock-taking context (events/hackathons/admission_rsvp.py:rsvp [with command]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/hackathons/team_workflow.py::lock_roster_locked::save#1': (
        'ec33097e03766d2fae16ea47862b49cb628c4cd8e8e6814b1d4d9cdcf7b29398',
        'the function takes select_for_update (team = get_object_or_404(HackathonTeam.objects.select_for_update(), pk=team_id, event_id=l) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_workflow.py::member_application::create#1': (
        'ad03a94cd97aa59ca1a8aec3d73039edb4ab1de5d8e9aacc6781b3d0ae70d165',
        'call-chain proof: every caller path ends inside a lock-taking context (events/hackathons/team_coordination.py:finder_profile [with command] | events/hackathons/team_invitations.py:join_request [with command] (+2 more callers)); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/hackathons/team_workflow.py::update::save#1': (
        '8865215f2bc6759a1ecc917bf5a49a448b494cad37fb9cc697a52ad009b8a577',
        'the function takes select_for_update (team = get_object_or_404(HackathonTeam.objects.select_for_update(), event=ctx.event, pk=te) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/invites.py::redeem_invite_locked::save#1': (
        '1c1afb81aca202e9c7f5349ba07c3bc31c9a94e297f938c73baea0fd21ecb121',
        'call-chain proof: every caller path ends inside a lock-taking context (events/invites.py:redeem_invite [with write_boundary]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/invites.py::resolve_for_account_locked::save#1': (
        'af7e4995e170879ea26af68e1596105492d07c998126b3a8116bd8d11c15e534',
        'call-chain proof: every caller path ends inside a lock-taking context (events/invites.py:resolve_for_account [with write_boundary]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/judging/ballot_invalidation.py::invalidate_peers_locked::save#1': (
        '23a1c06236f474ae9088cc3d6c70815fc51e08779abe88cc9ba089ceb25f3721',
        'the function takes select_for_update (peers = JudgeAssignment.objects.select_for_update().filter(round_id=assignment.round_id,) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/clone.py::copy_definitions_locked::create#1': (
        'c0188bfd48c7b3dd5a233f5d9a521fd4631d75d9b51a7b5c4c6d5c9cbb813f11',
        'call-chain proof: every caller path ends inside a lock-taking context (copy_programme_locked <- _duplicate_fenced <- events/services_clone.py:_duplicate_event [with fences]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/judging/clone.py::copy_definitions_locked::create#2': (
        'c0188bfd48c7b3dd5a233f5d9a521fd4631d75d9b51a7b5c4c6d5c9cbb813f11',
        'call-chain proof: every caller path ends inside a lock-taking context (copy_programme_locked <- _duplicate_fenced <- events/services_clone.py:_duplicate_event [with fences]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/judging/clone.py::copy_definitions_locked::create#3': (
        'c0188bfd48c7b3dd5a233f5d9a521fd4631d75d9b51a7b5c4c6d5c9cbb813f11',
        'call-chain proof: every caller path ends inside a lock-taking context (copy_programme_locked <- _duplicate_fenced <- events/services_clone.py:_duplicate_event [with fences]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/judging/clone.py::copy_definitions_locked::create#4': (
        'c0188bfd48c7b3dd5a233f5d9a521fd4631d75d9b51a7b5c4c6d5c9cbb813f11',
        'call-chain proof: every caller path ends inside a lock-taking context (copy_programme_locked <- _duplicate_fenced <- events/services_clone.py:_duplicate_event [with fences]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/judging/deposits.py::settle.run::save#1': (
        'f87e282b5141f5dcc19baf618e20e022f25711953745fce8229cd71e5dfef156',
        'the function takes select_for_update (row = HackathonProgrammeOptions.objects.select_for_update().filter(event=event).first()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/lifecycle.py::invalidate_snapshot_locked::save#1': (
        '5851cb329f7b0a1503b599431fe2ce9b8dd5899908fc05b5796df09b220df88e',
        'the function takes select_for_update (rounds = JudgingRound.objects.select_for_update().filter(event=event, pk__in=round_ids).or) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/options.py::update.run::save#1': (
        '7decd3ae07dad8087111c514fae45bc7c1cac0d37df6f9bd3b35de0843b90724',
        'the function takes select_for_update (row = HackathonProgrammeOptions.objects.select_for_update().filter(event=event).first()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/payouts.py::reverse_payout.run::create#1': (
        'a4c18fbe21ecd04ca43fe335fc68d013d77b670d6756a5cd3f1e08b3c027865e',
        'the function takes select_for_update (payout = HackathonPrizePayout.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/peoples_choice.py::update.run::save#1': (
        '7c4059e83087838c741ce2c83d4113405414ebc9da379905dc157734a844521a',
        'the function takes select_for_update (row = PeoplesChoiceConfig.objects.select_for_update().filter(event=event).first()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/peoples_choice_ballots.py::void.run::save#1': (
        '20558759343cb7b4bcb2ee8038a8aa9fd6064593e9b77295b3c102870dbe4e97',
        'the function takes select_for_update (vote = PeoplesChoiceVote.objects.select_for_update().filter(event=event, handle=handle).fi) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/peoples_choice_votes.py::cast.run::create#1': (
        '14174d443dcb88058b4abcb728906144f06c136d51d443903f405066bffdf868',
        'the function takes select_for_update (vote = PeoplesChoiceVote.objects.select_for_update().filter(event=event, voter=actor).firs) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/peoples_choice_votes.py::cast.run::save#1': (
        '14174d443dcb88058b4abcb728906144f06c136d51d443903f405066bffdf868',
        'the function takes select_for_update (vote = PeoplesChoiceVote.objects.select_for_update().filter(event=event, voter=actor).firs) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/prize_claims.py::clear_locked::save#1': (
        '2c5ad855b142997a8b08f1dfd1ca3a59e85804c78db21e269049e44d9d3af2e6',
        'the function takes select_for_update (claim = HackathonPrizeClaim.objects.select_for_update().filter(share=share).first()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/prize_claims.py::remove.run::save#1': (
        '405059be8ec659dcf730ab7e7b104c3f9cb2da68cffdbd6b62e388e18ead90b5',
        'the function takes select_for_update (claim = HackathonPrizeClaim.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/prize_claims.py::verify.run::save#1': (
        '006aa90443c36993092690d8c4327c795ae567c782ccd0886e11a0e70e817543',
        'the function takes select_for_update (claim = HackathonPrizeClaim.objects.select_for_update().select_related("share").filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/prize_outcomes.py::forfeit.run::save#1': (
        '4d3e84cb1deb597df0334e447636b5ee812b9f58e2101af48beca1194a22c8de',
        'the function takes select_for_update (share = HackathonPrizeShare.objects.select_for_update().filter(award=award, pk=values["sha) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/prize_shares.py::respond.run::save#1': (
        '05886492d1c7d586e3713c111ba7391bac1a904bd5f6403870d8f808beabc5fb',
        'the function takes select_for_update (share = HackathonPrizeShare.objects.select_for_update().filter(event=event, pk=share_id,) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/results_unpublish.py::unpublish.run::save#1': (
        '9c8d3d6867234d1150010dbfa4c1e55341821569335e7456c12fc7eff5a902bd',
        'the function takes select_for_update (state = ResultPublicationState.objects.select_for_update(of=("self",)).select_related() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/results_workflow.py::finalize.run::create#1': (
        'f16e3d031d64055f439137a6e6eaf2c8ff0501f257d169618a713ee4c0878440',
        'the function takes select_for_update (rounds = list(JudgingRound.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/results_workflow.py::finalize.run::create#2': (
        'f16e3d031d64055f439137a6e6eaf2c8ff0501f257d169618a713ee4c0878440',
        'the function takes select_for_update (rounds = list(JudgingRound.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/results_workflow.py::finalize.run::create#3': (
        'f16e3d031d64055f439137a6e6eaf2c8ff0501f257d169618a713ee4c0878440',
        'the function takes select_for_update (rounds = list(JudgingRound.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/scoring_workflow.py::rank.run::create#1': (
        '47446bf39d8f2a04ac876502106482e5c15b15322f7077c01707938e571cd414',
        'the function takes select_for_update (rows = list(round.assignments.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/scoring_workflow.py::rank.run::create#2': (
        '47446bf39d8f2a04ac876502106482e5c15b15322f7077c01707938e571cd414',
        'the function takes select_for_update (rows = list(round.assignments.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/scoring_workflow.py::rank.run::save#1': (
        '47446bf39d8f2a04ac876502106482e5c15b15322f7077c01707938e571cd414',
        'the function takes select_for_update (rows = list(round.assignments.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/loan_context_services.py::mutate::create#1': (
        'bee820a1c03ce461a54643c945d605cdcbb539a6779ed50e8791df6c4e21a2b2',
        'Event, Makerspace, EventRegistration, the HardwareRequest (line 119) and the EventLoanContext row (line 122) are all locked select_for_update(nowait) in this transaction before the insert; the unique request FK turns a late duplicate into IntegrityError (line 179)'),
    'apps/events/loan_context_services.py::mutate::save#1': (
        'bee820a1c03ce461a54643c945d605cdcbb539a6779ed50e8791df6c4e21a2b2',
        'the EventLoanContext row being saved is itself locked select_for_update(nowait) at line 122, after the Event, Makerspace, registration and request locks (lines 110-119), and the revision is compared (CAS) against the locked row before the write'),
    'apps/events/machine_booking_links.py::link_machine_booking::create#1': (
        '98ed50679961751b4a7583b207b8acc636d8519eac5323c4d20408c317ac2c3e',
        'the function takes select_for_update (booking = Booking.objects.select_for_update(of=("self",)).select_related("space__makerspac) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/mentoring/configuration_workflow.py::save_help_type.mutate::save#1': (
        'cfccd74aa2a553e602f411a3efb02bb684cc716a05dcb354ab5953bbbe5563dd',
        'the function takes select_for_update (row = get_object_or_404(EventHelpType.objects.select_for_update(), event=event, pk=type_id) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/mentoring/notifications.py::deliver_one::save#1': (
        '46e3bec7e21196ca87d6220b5ff5a07e7842c2139febcecf5f901b89f87434d6',
        'the function takes select_for_update (event = Event.objects.select_for_update().get(pk=seed.event_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/mentoring/round_management.py::save.mutate::save#1': (
        'd7236bb205d28e867c05ed8865e62c47f63b7cc26d96283a3648921ee4f7d3a4',
        'the function takes select_for_update (row = get_object_or_404(MentorRound.objects.select_for_update(), pk=round_id, event=event)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/orders_cancel.py::_cancel_locked::save#1': (
        '7d1a2c39ba30e838dcf9d50936e27664dbb66a3c93dbe09283bd7b481377b2cf',
        'the function takes select_for_update (order = EventOrder.objects.select_for_update().get(pk=order_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/orders_cancel.py::_cancel_seats_for_refund::save#1': (
        '7b66b60d5854102e40bcb7130326bc53cdbf27d62d4b7b979431590c54ac27fd',
        'the function takes select_for_update (seats = (EventOrderSeat.objects.select_for_update(of=("self",))) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/orders_claims.py::fill_seat::save#1': (
        '6cb8acffdff00bf89112392ce8d4a5d350e26f23b786df2210c70a591c6f0e8d',
        'the function takes select_for_update (seat = (EventOrderSeat.objects.select_for_update(of=("self",)).select_related("order", "li) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/orders_codes.py::spend::save#1': (
        'b367769e3546d2656afbf94217e2bb73c649bc6eaf4da1c5adef8b21bbcda279',
        'the function takes select_for_update (locked = EventPromoCode.objects.select_for_update().get(pk=promo.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/orders_refunds.py::pass_occurrence_cancelled::save#1': (
        '11fc473b94b88340987003ed62f027c070a958db8b80574b3e2f336ec1edc749',
        'the function takes select_for_update (seats = (EventOrderSeat.objects.select_for_update(of=("self",)).select_related("order", "l) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/orders_refunds.py::seat_cancelled::save#1': (
        '7ddc27d50cdc734e188a261103297743d02c5f9b8dbc41de4270cd409fc2c632',
        'the function takes select_for_update (seat = EventOrderSeat.objects.select_for_update(of=("self",)).select_related("order", "lin) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/orders_settlement.py::settle_locked::save#1': (
        'b2af62f583becdf2a5026d2810dfdcf470805cef9ab568cd6eb1ac74f62d6cf0',
        'the function takes select_for_update (order = EventOrder.objects.select_for_update().get(pk=order.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/orders_type_change.py::change_type::create#1': ('38fe5f3da8ff794e8f12a211a1c84c3c8f51a770c51bdf522ef8baf33e04ea9a', 'Event write boundary locks the event and owned registration through the pending-order lookup and new order insert.'),
    'apps/events/orders_type_change.py::change_type::create#2': ('38fe5f3da8ff794e8f12a211a1c84c3c8f51a770c51bdf522ef8baf33e04ea9a', 'The ticket change creates its hold in the same event-locked transaction as the authorized order and capacity check.'),
    'apps/events/orders_type_change.py::settle_type_change::save#1': ('b6d1dcf37e5041750da36ba04f1171b67b794fee6c44bbc47f408f0cce23a422', 'Settlement passes the locked order and locks the registration before rechecking ownership, status and ticket capacity.'),
    'apps/events/passes.py::save_pass_type::save#1': (
        '4bfe68ecf6d9af9879e78ec87b0ddca5fc01e3cd52ba34ec1df8bbad16dee294',
        'EventSeries row is locked select_for_update at passes.py:48 before the save; save_pass_type is the only writer of EventPassType (views_ticketing_money.py:127,142), so every pass-type write serialises on the series lock'),
    'apps/events/profile_photos/selection_workflow.py::select::create#1': (
        '27483b995b4e99cf497ce515487e1594f690d971afe3491f13c3bb1d91667766',
        'the function takes select_for_update (list(MakerspaceMembership.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/profile_photos/selection_workflow.py::select::save#1': (
        '27483b995b4e99cf497ce515487e1594f690d971afe3491f13c3bb1d91667766',
        'the function takes select_for_update (list(MakerspaceMembership.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/profile_photos/source_lifecycle.py::clear_selections::update#1': (
        '33064dfaf35bbf88ac0c665cf0fe05c5cdd1134ca49c6ba41caee828d3ff7b35',
        'the function takes select_for_update (selected = list(rows.select_for_update().order_by("pk"))) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/programme/broadcast_preview.py::campaign_command::execute#1': (
        '59ad89bd55bcf61a3a2b3a30843724afe2dedb09ce6e340668362a16f75d8d33',
        'the function takes select_for_update (row = EventBroadcast.objects.select_for_update().get(pk=campaign.pk, event=event)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/programme/draft_sources.py::prune_definition_drafts_locked::save#1': (
        '906c9d61ca71729e07c288430f0d5d26b965618dd574ceb45eac06ed351a8a54',
        'the function takes select_for_update (for parent in parents.select_for_update().order_by("pk"):) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/programme/form_lifecycle.py::archive_sources_locked::save#1': (
        'a2a5b5510c7e9fe982a6a76ea1b9eececb5246a22aa72dd79bcaaca54c9fcdfd',
        'parent is resolve_subject(subject, lock=True) (form_lifecycle.py:9), which row-locks the subject before the derivation rows at line 10'),
    'apps/events/programme/providers.py::append_stage_revision_locked::create#1': (
        '0ed836613cacd8b9ac92a697232c5978229d735cd16eef8cf4f58767929f97f6',
        'call-chain proof: every caller path ends inside a lock-taking context (append_locked <- events/staged_forms/stage_workflow.py:configure [with command]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    # 1290 sweep: re-pin promo redemption; reviewed guard still holds at apps/events/promos.py:57 (EventPromoCode row lock)
    'apps/events/promos.py::redeem_promo::save#1': (
        'c8bda87078e9484d47c10dee24651750bfebe1b8434efa7225da374629eb967c',
        'The registration transaction locks the promo row before checking kind, ticket scope, revocation, expiry and the usage cap, then increments uses while still holding the lock (apps/events/promos.py:57)'),
    'apps/events/reminders_payments.py::_expire_locked::save#1': (
        'bb94782e945284c053c77f9e1e61d8d1b10b25341cdf099de2d21690852b916e',
        'the function takes select_for_update (order = EventOrder.objects.select_for_update().get(pk=order_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/services_attendance_correction.py::correct_attendance::save#1': (
        'c41b318a2fa04077bad7b1508959b06b5d1126f795010b5331c32aa2a838a4d9',
        'the function takes select_for_update (EventAttendanceCertificate.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/services_attendance_correction.py::correct_attendance::save#2': (
        'c41b318a2fa04077bad7b1508959b06b5d1126f795010b5331c32aa2a838a4d9',
        'the function takes select_for_update (EventAttendanceCertificate.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/services_audience_organizations.py::replace_audience_organizations::bulk_create#1': (
        'f724944f5efd2d5d5b395e49dc2ee8188caec8e69a1a79d75e9ff43ab1e3e592',
        'the function takes select_for_update (existing = list(EventAudienceOrganization.objects.select_for_update().filter(event=locked)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/services_broadcasts.py::change_admitted::save#1': (
        '98e3c48a4d642951d57e020b529d16490d4aa45966fa1b35521d43312f4cbe8c',
        'call-chain proof: every caller path ends inside a lock-taking context (events/services_broadcasts.py:change [with write_boundary]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/services_calendar_feeds.py::issue_or_rotate_feed::create#1': (
        '38cbbf9391dbb602f7e4828e248b7091fbaa8ba9e9a8ad1ff10ae49bf77b0ba4',
        'the function takes select_for_update (locked_membership = MakerspaceMembership.objects.select_for_update().get(pk=membership.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/services_clone.py::_duplicate_fenced::create#1': (
        '8da11b86356057ccd5d39a417ea859978fba6f5d579e2dc6df84f7d1f02c1669',
        'call-chain proof: every caller path ends inside a lock-taking context (events/services_clone.py:_duplicate_event [with fences]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/services_clone.py::_duplicate_fenced::save#1': (
        '8da11b86356057ccd5d39a417ea859978fba6f5d579e2dc6df84f7d1f02c1669',
        'call-chain proof: every caller path ends inside a lock-taking context (events/services_clone.py:_duplicate_event [with fences]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/services_clone.py::_duplicate_fenced::save#2': (
        '8da11b86356057ccd5d39a417ea859978fba6f5d579e2dc6df84f7d1f02c1669',
        'call-chain proof: every caller path ends inside a lock-taking context (events/services_clone.py:_duplicate_event [with fences]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/services_clone.py::_duplicate_fenced::save#3': (
        '8da11b86356057ccd5d39a417ea859978fba6f5d579e2dc6df84f7d1f02c1669',
        'call-chain proof: every caller path ends inside a lock-taking context (events/services_clone.py:_duplicate_event [with fences]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/services_event_details.py::create_event::save#1': (
        'f35f820b73c40acb8612881075eb0b4a243b579477b416df1e0c33d9d63c632d',
        'the function takes select_for_update (locked_spaces = list(Makerspace.objects.select_for_update().filter(pk__in={makerspace.pk, ) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/services_event_details.py::update_event::save#1': (
        '941a74825734b27cc6b12a34f2fa44e84d2046c94e8e46624437bebf6288bc17',
        'locked is the Event row taken by _locked_event(event.pk) at services_event_details.py:102 (series locked first at line 100); the quoted series lock is only the parent'),
    'apps/events/services_feedback.py::_submit_identified_locked::create#1': (
        'a4efe2644b9d2e123a3ee35d93707496293bdf0274755d95570447d06fb546e6',
        'call-chain proof: every caller path ends inside a lock-taking context (events/services_feedback.py:submit_identified_feedback [with write_boundary]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/services_lifecycle.py::cancel::save#1': (
        '3d32a9ec5c8ca71d96076a2124e7214d9bd6234c63ea67566f95ca07d2e4889a',
        'the event row is locked by _lock_series_first and services._locked_event(event.pk) at services_lifecycle.py:108-109 before the save at line 116; the quoted registration lock is a later statement'),
    'apps/events/services_lifecycle.py::cancel::save#2': (
        '3d32a9ec5c8ca71d96076a2124e7214d9bd6234c63ea67566f95ca07d2e4889a',
        'the function takes select_for_update (for registration in EventRegistration.objects.select_for_update().filter(event=locked).ord) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/services_lifecycle.py::cancel::save#3': (
        '3d32a9ec5c8ca71d96076a2124e7214d9bd6234c63ea67566f95ca07d2e4889a',
        'the function takes select_for_update (for registration in EventRegistration.objects.select_for_update().filter(event=locked).ord) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/services_organizers.py::replace_organizers::bulk_create#1': (
        '7cf320e1a23b93792c167e3f2699894780d3b006fbee083c5595f99a821f5a5a',
        'the function takes select_for_update (locked_event = Event.objects.select_for_update().get(pk=event.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/services_registration_admission.py::create_pending_locked::save#1': (
        '4b03a33b037ef93f3b7dea0701742b3bd758dcfdf5cfda345bdbddcd1424a087',
        'call-chain proof: every caller path ends inside a lock-taking context (_submit_identified_locked <- events/services_feedback.py:submit_identified_feedback [with write_boundary] | events/certificates/issuance.py:create_pending [with event_command] (+2 more callers)); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
}

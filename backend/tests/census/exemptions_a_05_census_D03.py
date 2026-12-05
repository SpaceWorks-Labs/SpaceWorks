"""D03 per-site review, lane A (apps a-l), decision 827: exact key -> (AST fingerprint, site-specific reason)."""
EXEMPTIONS = {
    'apps/events/hackathons/team_lifecycle.py::eligibility_changed_locked::save#3': (
        'babc0eb516486b618c41c3fba7df71969c82c18a512a42119ea76f3648b60101',
        'membership is a child of the HackathonTeam locked select_for_update at team_lifecycle.py:34; runs inside command()/write_boundary, which row-locks the Event (events/services_write_boundary.py:149) and calls lock_domain_parents (hackathons/admission_transactions.py:172,261-271) so every HackathonTeam and HackathonApplicationCohort of the event is locked before any write; the application lock quoted by the generated reason is not what serialises this row'),
    'apps/events/hackathons/team_lifecycle.py::leave::save#1': (
        'ca8e278c5219cf53831302ad7f55e672a1a0a34030ababbcf0449c2cc54433f9',
        'the function takes select_for_update (team = get_object_or_404(HackathonTeam.objects.select_for_update(), pk=team_id, event=ctx.) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_lifecycle.py::lock::save#1': (
        '619386c56829fa458d14b968b2c958299d771a944a78d7513336a69c520fca8c',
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
        '76b66942416a6cdd4f382fe26f9fe25d607e6c82e1ec2303ccba9c03983174be',
        'the function takes select_for_update (rows = list(team.memberships.select_for_update().filter(state="active").order_by("pk"))) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_moderation.py::delete::save#2': (
        '76b66942416a6cdd4f382fe26f9fe25d607e6c82e1ec2303ccba9c03983174be',
        'the function takes select_for_update (rows = list(team.memberships.select_for_update().filter(state="active").order_by("pk"))) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_moderation.py::move_member::save#1': (
        'c018ce5682e96a94ca1c945c7909f00144411934b28d7f797839396bd0864c9f',
        'the function takes select_for_update (target = get_object_or_404(HackathonTeam.objects.select_for_update(), pk=data["to_team_id") before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_moderation.py::move_member::save#2': (
        'c018ce5682e96a94ca1c945c7909f00144411934b28d7f797839396bd0864c9f',
        'the function takes select_for_update (target = get_object_or_404(HackathonTeam.objects.select_for_update(), pk=data["to_team_id") before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_moderation.py::reopen::save#1': (
        '38c8c525eee21d732378b78e41a6a30f6496309673a490692f372efb19e17fcc',
        'the function takes select_for_update (team = get_object_or_404(HackathonTeam.objects.select_for_update(), pk=team_id, event=ctx.) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_moderation.py::restore::save#1': (
        '8613bfbbe84bbb307dc64d3b188cd0f03659029454d449db2031c773d39eff64',
        'the function takes select_for_update (rows = list(team.memberships.select_for_update().filter(state="removed", left_at=team.dele) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_moderation.py::restore::save#2': (
        '8613bfbbe84bbb307dc64d3b188cd0f03659029454d449db2031c773d39eff64',
        'the function takes select_for_update (rows = list(team.memberships.select_for_update().filter(state="removed", left_at=team.dele) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_workflow.py::create_solo_locked::create#2': (
        'dc3a26684c75b7f08f61319ea38afa359fbacea37d6a407167912008bb7aa0ed',
        'call-chain proof: every caller path ends inside a lock-taking context (events/hackathons/admission_rsvp.py:rsvp [with command]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/hackathons/team_workflow.py::lock_roster_locked::save#1': (
        '4b254ffb67994aa28a31a57ce6ee118064c0ccd8f5ec330d91d0f995069b7606',
        'the function takes select_for_update (team = get_object_or_404(HackathonTeam.objects.select_for_update(), pk=team_id, event_id=l) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/hackathons/team_workflow.py::member_application::create#1': (
        'ad03a94cd97aa59ca1a8aec3d73039edb4ab1de5d8e9aacc6781b3d0ae70d165',
        'call-chain proof: every caller path ends inside a lock-taking context (events/hackathons/team_coordination.py:finder_profile [with command] | events/hackathons/team_invitations.py:join_request [with command] (+2 more callers)); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/hackathons/team_workflow.py::update::save#1': (
        '8865215f2bc6759a1ecc917bf5a49a448b494cad37fb9cc697a52ad009b8a577',
        'the function takes select_for_update (team = get_object_or_404(HackathonTeam.objects.select_for_update(), event=ctx.event, pk=te) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/invites.py::redeem_invite_locked::save#1': (
        'c1c3f284f0def54338ff3dfb2a7a5a6282e118d9c319a4302ec4e122541087ae',
        'call-chain proof: every caller path ends inside a lock-taking context (events/invites.py:redeem_invite [with write_boundary]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/invites.py::resolve_for_account_locked::save#1': (
        '1c7d159a765d0a80728f9d90715c39eb2973faea9196edb4fbfdbdee1cafff06',
        'call-chain proof: every caller path ends inside a lock-taking context (events/invites.py:resolve_for_account [with write_boundary]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/judging/ballot_invalidation.py::invalidate_peers_locked::save#1': (
        '23a1c06236f474ae9088cc3d6c70815fc51e08779abe88cc9ba089ceb25f3721',
        'the function takes select_for_update (peers = JudgeAssignment.objects.select_for_update().filter(round_id=assignment.round_id,) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/clone.py::copy_definitions_locked::create#1': (
        'ad10a2c6bfb1f35310927662e391ac2548bf3ef42f50964d6d0f4afb84cbabd5',
        'call-chain proof: every caller path ends inside a lock-taking context (copy_programme_locked <- _duplicate_fenced <- events/services_clone.py:_duplicate_event [with fences]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/judging/clone.py::copy_definitions_locked::create#2': (
        'ad10a2c6bfb1f35310927662e391ac2548bf3ef42f50964d6d0f4afb84cbabd5',
        'call-chain proof: every caller path ends inside a lock-taking context (copy_programme_locked <- _duplicate_fenced <- events/services_clone.py:_duplicate_event [with fences]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/judging/clone.py::copy_definitions_locked::create#3': (
        'ad10a2c6bfb1f35310927662e391ac2548bf3ef42f50964d6d0f4afb84cbabd5',
        'call-chain proof: every caller path ends inside a lock-taking context (copy_programme_locked <- _duplicate_fenced <- events/services_clone.py:_duplicate_event [with fences]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/judging/clone.py::copy_definitions_locked::create#4': (
        'ad10a2c6bfb1f35310927662e391ac2548bf3ef42f50964d6d0f4afb84cbabd5',
        'call-chain proof: every caller path ends inside a lock-taking context (copy_programme_locked <- _duplicate_fenced <- events/services_clone.py:_duplicate_event [with fences]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/judging/deposits.py::settle.run::save#1': (
        '02e05f6ed1e073ee3f76e52d71c89ae19bfcb1efee4ea7655fdc72e4c8e0953e',
        'the function takes select_for_update (row = HackathonProgrammeOptions.objects.select_for_update().filter(event=event).first()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/lifecycle.py::invalidate_snapshot_locked::save#1': (
        '5851cb329f7b0a1503b599431fe2ce9b8dd5899908fc05b5796df09b220df88e',
        'the function takes select_for_update (rounds = JudgingRound.objects.select_for_update().filter(event=event, pk__in=round_ids).or) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/options.py::update.run::save#1': (
        '7decd3ae07dad8087111c514fae45bc7c1cac0d37df6f9bd3b35de0843b90724',
        'the function takes select_for_update (row = HackathonProgrammeOptions.objects.select_for_update().filter(event=event).first()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/payouts.py::reverse_payout.run::create#1': (
        'df6e40490806220554b74440b90fb1c20b8209e9ca6fca164e656a3490e3ccb9',
        'the function takes select_for_update (payout = HackathonPrizePayout.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/peoples_choice.py::update.run::save#1': (
        '7c4059e83087838c741ce2c83d4113405414ebc9da379905dc157734a844521a',
        'the function takes select_for_update (row = PeoplesChoiceConfig.objects.select_for_update().filter(event=event).first()) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/peoples_choice_ballots.py::void.run::save#1': (
        'ba7dfe592a93b588c7812206ab38bd3f82812ebe9345a6a6713a018ac1915f9c',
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
        '6ce5775324c03e7c70105c7305e4c86051e0e99697d3bfbc49b369df7127240e',
        'the function takes select_for_update (share = HackathonPrizeShare.objects.select_for_update().filter(award=award, pk=values["sha) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/prize_shares.py::respond.run::save#1': (
        '05886492d1c7d586e3713c111ba7391bac1a904bd5f6403870d8f808beabc5fb',
        'the function takes select_for_update (share = HackathonPrizeShare.objects.select_for_update().filter(event=event, pk=share_id,) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/results_unpublish.py::unpublish.run::save#1': (
        'c8eb1c6efbc270b401614707dfb8eff117e98ebe0515df05973af4ff265686e6',
        'the function takes select_for_update (state = ResultPublicationState.objects.select_for_update(of=("self",)).select_related() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/results_workflow.py::finalize.run::create#1': (
        'e3e9b02aa2b7817095ad5b80665f2dd2c08ec1715dc84528337d484509c607d2',
        'the function takes select_for_update (rounds = list(JudgingRound.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/results_workflow.py::finalize.run::create#2': (
        'e3e9b02aa2b7817095ad5b80665f2dd2c08ec1715dc84528337d484509c607d2',
        'the function takes select_for_update (rounds = list(JudgingRound.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/results_workflow.py::finalize.run::create#3': (
        'e3e9b02aa2b7817095ad5b80665f2dd2c08ec1715dc84528337d484509c607d2',
        'the function takes select_for_update (rounds = list(JudgingRound.objects.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/scoring_workflow.py::rank.run::create#1': (
        '5d11b22bde8b9600d2d82e7fc6c93da105ea3f71c55fdda557e75b6735c1c584',
        'the function takes select_for_update (rows = list(round.assignments.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/scoring_workflow.py::rank.run::create#2': (
        '5d11b22bde8b9600d2d82e7fc6c93da105ea3f71c55fdda557e75b6735c1c584',
        'the function takes select_for_update (rows = list(round.assignments.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/judging/scoring_workflow.py::rank.run::save#1': (
        '5d11b22bde8b9600d2d82e7fc6c93da105ea3f71c55fdda557e75b6735c1c584',
        'the function takes select_for_update (rows = list(round.assignments.select_for_update().filter() before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/loan_context_services.py::mutate::create#1': (
        '6b6fcf3dc2baef2628fa590c003d419aae13ac5312f351c751231d61453b4264',
        'Event, Makerspace, EventRegistration, the HardwareRequest (line 119) and the EventLoanContext row (line 122) are all locked select_for_update(nowait) in this transaction before the insert; the unique request FK turns a late duplicate into IntegrityError (line 179)'),
    'apps/events/loan_context_services.py::mutate::save#1': (
        '6b6fcf3dc2baef2628fa590c003d419aae13ac5312f351c751231d61453b4264',
        'the EventLoanContext row being saved is itself locked select_for_update(nowait) at line 122, after the Event, Makerspace, registration and request locks (lines 110-119), and the revision is compared (CAS) against the locked row before the write'),
    'apps/events/machine_booking_links.py::link_machine_booking::create#1': (
        '33d3f702bbc26760e4bc47d3b916f60994f9a584065ca6c007402cbd256f173b',
        'the function takes select_for_update (booking = Booking.objects.select_for_update(of=("self",)).select_related("space__makerspac) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/mentoring/configuration_workflow.py::save_help_type.mutate::save#1': (
        'd2ea8b4578d33353812ebfc80f155d0740a025b188c24d079511ca854857ffd9',
        'the function takes select_for_update (row = get_object_or_404(EventHelpType.objects.select_for_update(), event=event, pk=type_id) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/mentoring/notifications.py::deliver_one::save#1': (
        '6f6e5ac657bfb5ee6b129bfa30f89c41a477f06deae77ba75e7aade772b2019f',
        'the function takes select_for_update (event = Event.objects.select_for_update().get(pk=seed.event_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/mentoring/round_management.py::save.mutate::save#1': (
        'bf214b04ddebc8568185cd9faa053e1a92cb2a046121ace37046992ad16be853',
        'the function takes select_for_update (row = get_object_or_404(MentorRound.objects.select_for_update(), pk=round_id, event=event)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/orders_cancel.py::_cancel_locked::save#1': (
        '2eebde63dcebf6bd223a82ebcc925347dd40d98fb929d90b650c5d5b65278bd1',
        'the function takes select_for_update (order = EventOrder.objects.select_for_update().get(pk=order_id)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/orders_cancel.py::_cancel_seats_for_refund::save#1': (
        '7b66b60d5854102e40bcb7130326bc53cdbf27d62d4b7b979431590c54ac27fd',
        'the function takes select_for_update (seats = (EventOrderSeat.objects.select_for_update(of=("self",))) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/orders_claims.py::fill_seat::save#1': (
        'f625abce89e4ca4d176e9eb043668e96844333699df91b80e7923b98a2cb6ee4',
        'the function takes select_for_update (seat = (EventOrderSeat.objects.select_for_update(of=("self",)).select_related("order", "li) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/orders_codes.py::spend::save#1': (
        '4e9fa86be6cde806d04f1dea3727cdc02fab41b37b2927dff43d26f2db8adde5',
        'the function takes select_for_update (locked = EventPromoCode.objects.select_for_update().get(pk=promo.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/orders_refunds.py::event_cancelled::save#1': (
        'b840e95a5be73c8fe3477a127b16ba21d42d7e95fe2fb9ca3fd451811d496dd8',
        'the function takes select_for_update (for order in EventOrder.objects.select_for_update().filter(event=event).order_by("pk"):) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/orders_refunds.py::pass_occurrence_cancelled::save#1': (
        '17f5822e557ce5b542876d56e875aea145da4fa4695e09a1b2fbcee2007ab06d',
        'the function takes select_for_update (seats = (EventOrderSeat.objects.select_for_update(of=("self",)).select_related("order", "l) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/orders_refunds.py::seat_cancelled::save#1': (
        '65589a78240a8eb39b570d96eebd036e66b3fa4aecf62953792b915d92792c51',
        'the function takes select_for_update (seat = EventOrderSeat.objects.select_for_update(of=("self",)).select_related("order", "lin) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/orders_settlement.py::settle_locked::save#1': (
        '77804bfb26244ac19980b08bb1c0a9c51694014d255cd796fdb52916d2c14602',
        'the function takes select_for_update (order = EventOrder.objects.select_for_update().get(pk=order.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/orders_type_change.py::change_type::create#1': (
        'cce8af8e56d75b2bdc7fa5f60867819694bc1ef533b5a74fcc50c11fdc738f97',
        'the function takes select_for_update (row = EventRegistration.objects.select_for_update().select_related("event__makerspace").ge) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/orders_type_change.py::change_type::create#2': (
        'cce8af8e56d75b2bdc7fa5f60867819694bc1ef533b5a74fcc50c11fdc738f97',
        'the function takes select_for_update (row = EventRegistration.objects.select_for_update().select_related("event__makerspace").ge) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/orders_type_change.py::settle_type_change::save#1': (
        '9b830c6f7bd4547bf38a763cd4fac4e2df336c97042011e24f6a6f57ebe9df5c',
        'only caller is orders_settlement.settle_locked (line 90), which loads the EventOrder select_for_update at orders_settlement.py:80 and passes that locked order in'),
    'apps/events/passes.py::save_pass_type::save#1': (
        'dc9ed01c9abdd5acd9e79d04db0948007cbd602a34c5914edc084eea7e529892',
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
    'apps/events/programme/commands.py::_execute_fenced::create#1': (
        '1474ef1a8fe52979a617ef2f9df5ab1cd960ccd2b055ff802b6bb24c861be825',
        'call-chain proof: every caller path ends inside a lock-taking context (events/programme/commands.py:execute_command [with write_boundary]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/programme/commands.py::_execute_fenced::execute#1': (
        '1474ef1a8fe52979a617ef2f9df5ab1cd960ccd2b055ff802b6bb24c861be825',
        'call-chain proof: every caller path ends inside a lock-taking context (events/programme/commands.py:execute_command [with write_boundary]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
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
        'b8362c61eda00a2ba82efe5c1add6fccef234f518de44aaf770455c76aa65d67',
        'The registration transaction locks the promo row before checking kind, ticket scope, revocation, expiry and the usage cap, then increments uses while still holding the lock (apps/events/promos.py:57)'),
    'apps/events/reminders_payments.py::_expire_locked::save#1': (
        'a116f0ec47cc51c4e26a7e96200168c0ab6f2afdec646c0d70398a14f12ef6b8',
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
        'a25b96f15f8246f0b83a681c6d2c2b213ee30a7c4bebb82620369ff62cdfea52',
        'call-chain proof: every caller path ends inside a lock-taking context (events/services_broadcasts.py:change [with write_boundary]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/services_calendar_feeds.py::issue_or_rotate_feed::create#1': (
        '70c94ffce30aad529c7b9eabcbd3fd3fbd17249ae44cc8c963f62c91c8dd14f0',
        'the function takes select_for_update (locked_membership = MakerspaceMembership.objects.select_for_update().get(pk=membership.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/services_clone.py::_duplicate_fenced::create#1': (
        '248c70ec11eccff2beb192fe3a1504a60839fca94e7eb6ec434f073a5d0d3e7d',
        'call-chain proof: every caller path ends inside a lock-taking context (events/services_clone.py:_duplicate_event [with fences]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/services_clone.py::_duplicate_fenced::save#1': (
        '248c70ec11eccff2beb192fe3a1504a60839fca94e7eb6ec434f073a5d0d3e7d',
        'call-chain proof: every caller path ends inside a lock-taking context (events/services_clone.py:_duplicate_event [with fences]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/services_clone.py::_duplicate_fenced::save#2': (
        '248c70ec11eccff2beb192fe3a1504a60839fca94e7eb6ec434f073a5d0d3e7d',
        'call-chain proof: every caller path ends inside a lock-taking context (events/services_clone.py:_duplicate_event [with fences]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/services_clone.py::_duplicate_fenced::save#3': (
        '248c70ec11eccff2beb192fe3a1504a60839fca94e7eb6ec434f073a5d0d3e7d',
        'call-chain proof: every caller path ends inside a lock-taking context (events/services_clone.py:_duplicate_event [with fences]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/services_event_details.py::create_event::save#1': (
        'd4f891c1c9a719101bacdce73b5ab5148f06e896dfe4b089874604da19f276c8',
        'the function takes select_for_update (locked_spaces = list(Makerspace.objects.select_for_update().filter(pk__in={makerspace.pk, ) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/services_event_details.py::update_event::save#1': (
        '29b18eb9b4e52768004fec7e6e458d4da6e4413c1e54fb346010d6a67c2ef76a',
        'locked is the Event row taken by _locked_event(event.pk) at services_event_details.py:102 (series locked first at line 100); the quoted series lock is only the parent'),
    'apps/events/services_feedback.py::_submit_identified_locked::create#1': (
        'ad06444c4615536b3e6e26fd96c713ba7223989a8591644c5fe86a1ee44dfcab',
        'call-chain proof: every caller path ends inside a lock-taking context (events/services_feedback.py:submit_identified_feedback [with write_boundary]); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
    'apps/events/services_lifecycle.py::cancel::save#1': (
        'd56fb1049d78fb9dca24ef4acd2ccb7d74cb96b0ddfdb560fbaf9088988d97e8',
        'the event row is locked by _lock_series_first and services._locked_event(event.pk) at services_lifecycle.py:108-109 before the save at line 116; the quoted registration lock is a later statement'),
    'apps/events/services_lifecycle.py::cancel::save#2': (
        'd56fb1049d78fb9dca24ef4acd2ccb7d74cb96b0ddfdb560fbaf9088988d97e8',
        'the function takes select_for_update (for registration in EventRegistration.objects.select_for_update().filter(event=locked).ord) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/services_lifecycle.py::cancel::save#3': (
        'd56fb1049d78fb9dca24ef4acd2ccb7d74cb96b0ddfdb560fbaf9088988d97e8',
        'the function takes select_for_update (for registration in EventRegistration.objects.select_for_update().filter(event=locked).ord) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/services_organizers.py::replace_organizers::bulk_create#1': (
        'ea63b30aeadeb59190867a8e620e83d566dcc713147508d1be5ccb766789ba05',
        'the function takes select_for_update (locked_event = Event.objects.select_for_update().get(pk=event.pk)) before its writes, so concurrent callers serialise on that lock and the state checks run under it'),
    'apps/events/services_registration_admission.py::create_pending_locked::save#1': (
        '4d448be7048c6db9fae060bb93f8c2eb8cb41f291d77df5ae4d8a7804c853e75',
        'call-chain proof: every caller path ends inside a lock-taking context (_submit_identified_locked <- events/services_feedback.py:submit_identified_feedback [with write_boundary] | events/certificates/issuance.py:create_pending [with event_command] (+2 more callers)); that context takes the programme fences/event row locks (write_boundary, command or locked_asset) before any write, so the mutation is serialised per event'),
}

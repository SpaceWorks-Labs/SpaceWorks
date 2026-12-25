"""DECLARED notify rows for apps/events writers whose producer the call graph cannot see (decision 626).

The producers sit behind a plain function the writer calls (``notice``, ``prize_step_notice``, ``payout_recorded_notice``), a
Celery task (``send_attendance_round_task``) or ``services.notify_event_lifecycle``; each row names the writer family, the
catalogue event keys and one cited behavioural test (re-read by ``assert_cited``). Format: families_notify_census_D15.RULES.
"""
P = "tests/events/"
NOTICES = P + "programme/judging/test_provider_notices.py::"
LIFECYCLE = P + "test_notifications.py::"

ROWS = (
    ("events-judge-assignment-notices", r"^apps/events/judging/(ballot_invalidation\.py::invalidate_peers_locked|lifecycle\.py::invalidate_snapshot_locked|reinstate\.py::_restore|round_workflow\.py::assign(\.run)?)$",
     "decision 626: judge assignment and invalidation go through judging.boundary.notice (judge_assigned / assignment_invalidated) to the judge",
     ("judge_assigned", "assignment_invalidated"), (NOTICES + "test_invalidation_notice_needs_current_version_and_live_judge", "assignment_invalidated")),
    ("events-results-email-notice", r"^apps/events/judging/options\.py::send_results_email\.run$",
     "decision 626: the organiser's send-results-email command emits results_published once through judging.boundary.notice",
     ("results_published",), ("tests/l21b_local/test_money_and_switches.py::test_results_email_follows_the_switch_and_send_now_works_once", "results_published")),
    ("events-voting-open-notice", r"^apps/events/judging/peoples_choice\.py::update\.run$",
     "decision 626: opening People's Choice voting mails the voting-open notice (peoples_choice_open) when the open_email switch is on",
     ("peoples_choice_open",), ("tests/peoples_choice_local/test_registries.py::test_the_voting_open_email_is_off_by_default_and_follows_the_switch", "peoples_choice_open")),
    ("events-stage-promotion-notice", r"^apps/events/submissions/stage_promotion\.py::promote_next$",
     "decision 626: promoting a team to the next stage sends stage_promoted when the shortlist_email option is on (WEAK citation: catalogue/registry only, behavioural test is a follow-up)",
     ("stage_promoted",), ("tests/test_notification_template_registry.py::test_personal_only_chat_exclusions_are_explicit_registered_events", "stage_promoted")),
    ("events-prize-step-notices", r"^apps/events/judging/(prize_claims\.py::verify\.run|prize_shares\.py::propose\.run|prize_outcomes\.py::(forfeit|fulfil)(\.run)?)$",
     "decision 626/628: each prize step tells the winner through prize_notices.prize_step_notice (verified / split proposed / forfeited / fulfilled)",
     ("prize_claim_verified", "prize_split_proposed", "prize_forfeited", "prize_recovery_closed", "prize_claim_reopened", "prize_fulfilled"), (P + "test_notice_proofs_d15_prize_steps.py::test_each_prize_step_tells_the_winner_once_and_a_replay_or_unknown_step_none", '"prize_forfeited"', "KINDS")),
    ("events-prize-payout-notice", r"^apps/events/judging/(payouts\.py::record_payout\.run|peoples_choice_payouts\.py::record_payout\.run)$",
     "decision 626: recording a prize payout tells the recipient through payout_notices.payout_recorded_notice (prize_payout_recorded)",
     ("prize_payout_recorded",), ("tests/parity_0120/fix_hack/test_notice_proofs_d15_prize_flow.py::test_verifying_a_claim_and_recording_the_payout_tell_the_winner_once_and_a_refused_payout_none", '"prize_payout_recorded"', "claim_not_verified")),
    ("events-mentor-help-notices", r"^apps/events/(mentoring/notifications\.py::(escalate|deliver_one)|mentoring/round_triggers\.py::fire_locked|contributions/notifications\.py::deliver_one)$",
     "decision 626: a mentor help request raises its personal notice through help_workflow.notice_locked / enqueue_on_commit and deliver_one is the delivery of that contributor notice",
     ("mentor_help_alert",), ("tests/events/test_notice_cold_admission_r26_cx11a.py::test_escalation_admits_before_preparation", 'kind="attention").count() == 1', "worker.escalate(event_id=world.event.pk) == 0")),
    ("events-approval-digest", r"^apps/events/approval_digest\.py::send_for_space$",
     "decision 613/583: the digest sweep emits one approval_digest envelope per organiser and window through the send_for_space.deliver closure that run_admitted calls (the call graph cannot follow that reference)",
     ("approval_digest",), ("tests/l2_local/test_approval_digest.py::test_off_sends_nothing_and_on_sends_one_per_window", "digests().get(recipient=staff)", "event.approval_digest_sent")),
    ("events-attendance-round", r"^apps/events/attendance_confirmation\.py::send$",
     "decision 626: the staff send queues send_attendance_round_task, whose deliver_round emits attendance_confirmation / attendance_reminder",
     ("attendance_confirmation", "attendance_reminder"), ("tests/l21a_local/test_attendance_and_reaccept.py::test_staff_send_once_per_12_hours_and_a_reminder_needs_a_first_ask", "attendance_not_asked", "429")),
    ("events-lifecycle-transition", r"^apps/events/services_lifecycle\.py::_transition$",
     "decision 626: publish / cancel / complete call services.notify_event_lifecycle once per transition",
     ("published", "cancelled", "completed"), (LIFECYCLE + "test_each_event_service_lifecycle_reaches_fanout_once", "published", "cancelled", "completed")),
    ("events-registration-rejected", r"^apps/events/services_registration_state\.py::reject_registration$",
     "decision 626: rejecting a pending or waitlisted registration calls services.notify_event_lifecycle(registration_rejected)",
     ("registration_rejected",), (LIFECYCLE + "test_approval_lifecycle_uses_catalogued_notification_events", "registration_rejected")),
    ("events-feedback-survey-notice", r"^apps/events/services_feedback\.py::open_survey$",
     "decision 628: opening the feedback survey calls feedback_notices.survey_open_notice, which tells the attendees once per opening (feedback_survey_opened)",
     ("feedback_survey_opened",), (P + "test_notice_proofs_d15_628.py::test_opening_the_feedback_survey_tells_the_attendees_once_per_opening", '"feedback_survey_opened"', "ATTENDED")),
    ("events-venue-fee-charge-notice", r"^apps/events/venue_fees\.py::charge$",
     "decision 626/620: a venue-fee debt is raised through raise_priced, whose create_payment seam sends the payer's charge_raised notice",
     ("charge_raised",), (P + "test_notice_proofs_d15_venue_fee.py::test_the_venue_fee_charge_tells_the_payer_once_and_a_second_charge_none", '"charge_raised"', "venue_fee_charged")),
)

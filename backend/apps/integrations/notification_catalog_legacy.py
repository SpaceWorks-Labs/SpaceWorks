"""Reviewed existing transports, separate from tenant defaults and live authority.

These finite groups name the owning adapters, not guessed category capabilities.
An envelope can use addressed text only when its event/audience has a reviewed
scalar projection. Direct mail and signed webhooks never advertise chat or push.
"""
PERSONAL = ("email", "in_app", "native_push", "telegram", "slack", "mattermost", "discord")
MAIL = ("email",)
WEBHOOK = ("webhook",)


def group(category, source, events, audiences=("requester", "staff"), *, media=PERSONAL, rooms=False,
          transport="envelope", quiet=True):
    return tuple((category, event, source, audience, media, rooms and audience == "staff", transport, quiet)
                 for event in events.split() for audience in audiences)


ROWS = (
    *group("api_access", "apiclients.request", "api_key_request_resolved", rooms=True),
    *group("api_access", "makerspaces.subdomain", "subdomain_request_resolved", rooms=True),
    *group("api_access", "operations.email_failure", "email.failed", ("staff",)),
    *group("api_access", "operations.report_ready", "scheduled_report", ("requester",)),
    *group("api_access", "backup.space_restore", "space_restore_completed space_restore_failed", ("staff",)),
    *group("api_access", "encryption.key_job", "emergency_rekey_started emergency_rekey_completed emergency_rekey_failed", ("staff",)),
    *group("api_access", "tenant_migration.selfhost_move", "selfhost_move_status", ("staff",)),
    *group("api_access", "accounts.staff_role", "staff_role_granted", ("member",)),
    *group("api_access", "accounts.authority_summary",
           "staff_role_changed staff_role_revoked authority_changed access_restricted access_restored", ("staff",)),
    *group("api_access", "organization.authority_operational", "authority_granted", ("member",), media=MAIL, transport="mail"),
    *group("api_access", "accounts.authority_change",
           "staff_role_changed staff_role_revoked authority_changed access_restricted access_restored",
           ("member",), media=MAIL, transport="mail", quiet=False),
    *group("api_access", "accounts.security_alert", "security_login_new_device security_password_changed security_mfa_changed security_account_locked",
           ("user",), media=MAIL, transport="mail", quiet=False),
    *group("api_access", "accounts.security_medium", "security_login_new_device security_password_changed security_mfa_changed",
           ("member",), media=("sms", "whatsapp", "native_push", "telegram", "slack", "mattermost", "discord"), quiet=False),
    *group("api_access", "accounts.authority_medium", "staff_role_changed staff_role_revoked authority_changed access_restricted access_restored",
           ("member",), media=("sms", "whatsapp", "native_push", "telegram", "slack", "mattermost", "discord"), quiet=False),
    *group("bookings", "bookings.lifecycle", "created confirmed rejected cancelled restored completed no_show", rooms=True),
    *group("bookings", "bookings.grant_alert", "created confirmed rejected cancelled restored completed no_show reminder", ("member",)),
    *group("bookings", "bookings.reminder", "reminder", rooms=True),
    *group("bookings", "bookings.outcome", "arrival_reversed issue_resolved", ("requester", "staff", "member")),
    *group("bookings", "bookings.hours_bank", "hours_bank_low", ("staff",)),
    *group("bookings", "events.linked_booking_notice", "linked_event_changed", rooms=True),
    *group("bookings", "maintenance.room_outage", "room_outage", rooms=True),
    *group("bookings", "webhook", "booking_loan_linked booking_loan_unlinked", ("integration",), media=WEBHOOK, transport="webhook"),
    *group("certifications", "machines.certification", "granted revoked expiring expired"),
    *group("certifications", "machines.access_grant", "granted revoked expiring"),
    *group("devices", "devices.state_edge", "offline recovered", ("staff",), rooms=True),
    *group("devices", "devices.adapter_event", "adapter_attention adapter_runout adapter_job_review", ("staff",), rooms=True),
    *group("devices", "devices.adapter_event", "adapter_detection", rooms=True),
    *group("devices", "devices.adapter_event", "adapter_session_ending", ("requester",)),
    *group("devices", "devices.adapter_access", "adapter_access_denied", ("staff",), rooms=True),
    *group("events", "events.lifecycle", "published cancelled completed registration_created registration_pending_approval registration_waitlisted "
           "registration_approved registration_rejected registration_cancelled registration_restored registration_promoted registration_attended "
           "series_published series_cancelled series_completed series_generation_failed", rooms=True),
    *group("events", "events.reminder", "reminder", ("requester",)),
    *group("events", "events.grant_staff", "published cancelled completed registration_created registration_pending_approval registration_waitlisted "
           "registration_approved registration_rejected registration_cancelled registration_restored registration_promoted registration_attended "
           "series_published series_cancelled series_completed series_generation_failed", ("member",)),
    *group("events", "events.application", "application_submitted application_offered application_waitlisted application_rejected "
           "application_confirmed application_declined application_expired application_withdrawn rsvp_extended event_cancelled", ("member",)),
    *group("events", "events.approval_digest", "approval_digest", ("staff", "member")),
    *group("events", "events.certificate", "certificate_ready certificate_revoked", ("requester",)),
    *group("events", "events.certificate_signature", "certificate_signature_requested", ("member",)),
    *group("events", "events.certificate_batch", "certificate_batch_incomplete", ("member",)),
    *group("events", "events.application_stage", "application_stage_advanced", ("member",)),
    *group("events", "events.attendance", "attendance_confirmation attendance_reminder", ("member",)),
    *group("events", "events.attendance_reply", "attendance_replied", ("staff",)),
    *group("events", "events.collaboration", "collaboration_invited collaboration_accepted collaboration_declined "
           "collaboration_removed collaboration_left", ("staff",)),
    *group("events", "events.crew", "crew_invited crew_decided", ("member",)),
    *group("events", "events.linked_booking_change", "linked_booking_changed", ("staff",), rooms=True),
    *group("events", "webhook", "event_booking_linked event_loan_linked event_loan_unlinked", ("integration",), media=WEBHOOK, transport="webhook"),
    *group("events", "events.mentor_help", "mentor_help_update", ("member",)),
    *group("events", "events.order", "order_confirmed order_payment_reminder order_abandoned ticket_type_changed pass_occurrence_cancelled", ("requester",)),
    *group("events", "events.pay_window", "pay_window_opened pay_window_expired", ("requester",)),
    *group("events", "events.prize_payout", "prize_payout_recorded", ("requester",)),
    *group("events", "events.prize_step", "prize_split_proposed prize_claim_verified prize_forfeited prize_recovery_opened prize_recovery_closed prize_claim_reopened prize_fulfilled prize_split_changed", ("requester",)),
    *group("events", "events.feedback_survey", "feedback_survey_opened", ("requester",)),
    *group("events", "events.removal", "registration_removed", ("requester",)),
    *group("events", "events.ticket_resend", "ticket_resent", ("requester",)),
    *group("events", "events.team", "team_join_declined team_join_requested team_disbanded team_eligibility_changed "
           "team_leadership_transferred team_member_removed team_membership_updated team_reopened", ("member",)),
    *group("events", "events.team_invite", "team_invited", ("member",)),
    *group("events", "events.ticket_claim", "ticket_claim_invite", ("requester",), media=MAIL, transport="mail"),
    *group("events", "events.ticket_transfer", "ticket_transfer_received", ("requester",), media=MAIL, transport="direct"),
    *group("events", "events.ticket_transfer_accepted", "ticket_transfer_accepted", ("requester",)),
    *group("events", "events.ticket_pay_link", "ticket_pay_link", ("requester",), media=MAIL, transport="direct"),
    *group("events", "events.invite_update", "registration_updated", ("requester",)),
    *group("events", "apps.events.mentoring.chat_alerts.post_help_alert", "mentor_help_alert", ("staff",),
           media=("telegram", "slack", "mattermost", "discord"), rooms=True, transport="room"),
    *group("hardware_requests", "hardware.request", "submitted accepted rejected issued partially_returned returned closed_with_issue cancelled expired", rooms=True),
    *group("hardware_requests", "hardware.loan_reminder", "return_reminder overdue_escalated pickup_expiring"),
    *group("hardware_requests", "hardware.charge", "deposit_raised late_fee_raised rental_raised damage_charged lost_charged", ("staff",), rooms=True),
    *group("hardware_requests", "hardware.fee_waiver", "fees_waived", ("staff",), rooms=True),
    *group("hardware_requests", "hardware.problem_report", "problem_report.filed", ("staff",), rooms=True),
    *group("hardware_requests", "hardware.outcome", "return_due_changed", ("requester",)),
    *group("hardware_requests", "hardware.outcome", "problem_report_triaged"),
    *group("hardware_requests", "hardware.outcome", "kiosk_replay_unmet_rules", ("staff",)),
    *group("hardware_requests", "hardware.renewal", "renewed"),
    *group("hardware_requests", "hardware.waitlist", "waitlist_offer", ("requester",)),
    *group("hardware_requests", "inventory.watch", "back_available", ("requester",)),
    *group("hardware_requests", "events.linked_loan_notice", "linked_event_changed", ("requester",)),
    *group("maintenance", "machines.maintenance", "schedule_created schedule_updated schedule_deactivated logged schedule_completed due_soon overdue", ("staff",), rooms=True),
    *group("maintenance", "maintenance.incident", "incident_reported", ("staff",), rooms=True),
    *group("maintenance", "apps.maintenance.repairs.channels.send", "repair_dispatched", ("staff",),
           media=("email", "telegram", "sms", "whatsapp"), transport="direct"),
    *group("members", "membership.lifecycle", "joined verified cancelled member_joined", ("requester", "staff")),
    *group("members", "membership.lifecycle", "approved", ("requester", "staff")),
    *group("members", "membership.application", "request_pending declined awaiting_payment payment_due changes_requested"),
    *group("members", "membership.application", "resubmitted form_completed", ("staff",)),
    # Decision 975: request-first form owed, its reminder, and a staff hold (owner notices).
    *group("members", "membership.application", "accepted_awaiting_form form_reminder held"),
    *group("members", "membership.application", "plan_closed plan_pay_by refund_due"),
    *group("members", "membership.term", "renewal_due lapsed renewal_failed renewed grace_started", ("requester",)),
    *group("members", "membership.broadcast", "broadcast", ("requester",)),
    *group("members", "membership.vouch", "vouched", ("requester", "staff")),
    *group("members", "membership.erasure", "erasure_approved erasure_rejected erasure_recorded", ("requester",)),
    *group("members", "membership.data_export", "data_export_ready", ("requester",)),  # decision 2125
    *group("members", "card_designs.card_notice", "card_issued event_card_issued programme_card_decided"),
    *group("members", "card_designs.design", "card_design_pending", ("staff",)),
    *group("members", "card_designs.design", "card_design_withdrawn", ("requester",)),
    *group("members", "card_designs.photo_request", "card_photo_requested", ("requester",)),
    *group("members", "card_designs.job", "card_job_finished", ("requester",)),
    *group("members", "membership.guest_pass", "guest_pass_issued guest_pass_expiring guest_pass_sponsor_notice", ("requester",)),
    *group("members", "events.join_followup", "join_followup", ("requester",)),
    *group("members", "members.guardian_consent", "guardian_consent_requested guardian_consent_ended", ("requester",)),
    *group("members", "members.guardian_consent", "guardian_declined", ("staff",)),
    *group("members", "members.details_needed", "details_needed", ("requester",)),
    *group("members", "members.lost_found", "lost_found_claim_declined", ("requester",)),
    *group("members", "members.capability", "member_capability_changed", ("requester",)),
    *group("payments", "payments.price_drop", "price_drop_settled", ("requester",)),
    *group("members", "members.profile_open", "profile_opened", ("member",), media=("in_app", "native_push")),
    *group("payments", "payments.ledger", "charge_raised payment_due_soon payment_due_today payment_overdue payment_received refund_issued payment_failed manual_reminder"),
    *group("payments", "payments.document", "document_issued", ("requester",)),
    *group("payments", "payments.refund_case", "refund_due_opened refund_request_received refund_request_approved refund_request_declined refund_approval_failed refund_case_opened_member"),
    *group("payments", "payments.l5", "paid_claim_received paid_claim_confirmed paid_claim_rejected settlement_awaiting_confirmation capture_flagged dispute_opened checkout_unverifiable refund_needs_check"),
    *group("payments", "payments.donations", "donation_received pledge_due", ("requester",)),
    *group("payments", "payments.donations", "perk_due", ("staff",), rooms=True),
    *group("payments", "shop.order", "shop_order_placed shop_order_paid shop_order_ready shop_order_lapsed shop_order_pickup_moved_to_space "
           "shop_order_collected shop_order_cancelled shop_order_reminder shop_order_receipt", ("requester",)),
    *group("payments", "shop.order", "shop_order_new shop_order_unfulfilled", ("staff",), rooms=True),
    *group("payments", "shop.stock", "shop_low_stock", ("staff",), rooms=True),
    *group("payments", "webhook", "shop_order_ready_for_pickup shop_order_picked_up shop_order_delivered shop_order_pickup_moved",
           ("integration",), media=WEBHOOK, transport="webhook"),
    *group("printing", "machines.service", "submitted accepted started rejected completed failed collected reprinted cancelled", rooms=True),
    *group("printing", "machines.service", "next", ("requester",)),
    *group("printing", "machines.job", "changes_requested quoted quote_approved quote_expired requeued uncollected", rooms=True),
    *group("printing", "machines.job", "quote_reminder pickup_reminder", ("requester",)),
    *group("printing", "machines.job", "resubmitted quote_declined no_show_flagged", ("staff",), rooms=True),
    *group("printing", "machines.session", "session_auto_stopped", ("requester",)),
    *group("stock", "inventory.threshold", "low_stock", ("staff",), rooms=True),
    *group("stock", "machines.procurement", "procurement_received to_buy_created", ("staff",), rooms=True),
    *group("stock", "operations.stocktake", "scheduled completed", ("staff",), rooms=True),
    *group("presence", "presence.expiry", "expired", ("member",), media=("in_app", "native_push")),
    *(row for category in ("hardware_requests", "bookings", "maintenance") for row in (
        *group(category, "maintenance.issue_report", "issue_reported repair_quote_pending", ("staff",), rooms=True),
        *group(category, "maintenance.repair_closed", "repair_closed", ("requester",)),
    )),
    *(row for category in ("hardware_requests", "bookings") for row in group(category,
        "maintenance.subject_schedule", "maintenance_due_soon maintenance_overdue", ("staff",), rooms=True)),
    *(row for category in ("events", "bookings", "members") for row in group(category,
        "integrations.invitation", "invitation", ("member",))),
)

# Decision 976 (COMP-1): the operational notice events.
from .notification_catalog_wiring import ROWS as _WIRING_ROWS
ROWS += _WIRING_ROWS

# Private money review queues default to inbox. Explicit personal choices can
# select the other reviewed private media; there is never a room leg.
from .notification_catalog_money import REIMBURSEMENT_KINDS, REVIEW_KINDS, PAYOUT_KINDS
ROWS += (
    *group("events", "event.reimbursement", " ".join("reimbursement." + key for key in REIMBURSEMENT_KINDS), ("member",)),
    *group("events", "event.reimbursement.queue", " ".join("reimbursement." + key for key in REVIEW_KINDS), ("staff",)),
    *group("payments", "finance.event_payout", " ".join("event_payout." + key for key in PAYOUT_KINDS), ("member",)),
    *group("payments", "finance.event_payout.review", "event_payout.payee_review_required", ("staff",)),
)


def descriptors(category, event):
    from .messaging.projections import PROJECTION_KEYS
    from .notification_catalog_events_programme import MENTOR_HELP_PERSONAL_EVENT
    from .dispatch_policy import never_deferred
    from .notification_money_timing import QUEUES
    result = []
    for feature, key, source, audience, media, rooms, transport, quiet in ROWS:
        if (feature, key) != (category, event):
            continue
        projection = (feature, key, "member" if audience == "requester" else audience)
        addressed = ("sms", "whatsapp") if transport == "envelope" and media == PERSONAL and projection in PROJECTION_KEYS else ()
        if feature == "events" and key == MENTOR_HELP_PERSONAL_EVENT:
            addressed = tuple(channel for channel in addressed if channel != "sms")
        stream = {"hardware_requests": "hardware", "members": "membership"}.get(feature, feature)
        quiet = quiet and transport == "envelope" and not never_deferred(stream, key)
        digest = ("event_option_email_only" if quiet and key in QUEUES and source in {
            "event.reimbursement.queue", "finance.event_payout.review"} else "none")
        result.append({"source_kind": source, "event": key, "audience": audience,
            "media": media + addressed, "rooms": rooms, "transport": transport,
            "timing": "immediate", "quiet_hours": quiet, "digest": digest,
            "recipient_policy": "live_source_and_current_recipient",
            "unsupported_reason": "unreviewed_projection_or_transport"})
    return result

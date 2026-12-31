"""Whom a notice's text was written for: the person it reaches as themselves, or staff doing their work.

``audience`` says who may be reached. A door helper or room manager without a staff role is reached as a "member",
but reads the staff text, which can name the visitor. The answer is stored on the envelope and on the inbox row, and a
person's own file copies only text written for them (decision 2216).
"""

RECIPIENT, STAFF = "recipient", "staff"
CHOICES = [(RECIPIENT, RECIPIENT), (STAFF, STAFF)]
OWN_AUDIENCES = frozenset({"requester", "member", "owner", "user", "applicant"})
#: Closed lists: a kind that is in none of them is stored as staff text, so a forgotten one stays out of people's files.
#: tests/integrations/test_notification_written_for.py reads every kind the code sends and asks for it here.
OWN_TEXT = frozenset("""
    accounts.authority_medium accounts.security_medium accounts.staff_role apiclients.request bookings.broadcast
    bookings.lifecycle bookings.outcome bookings.reminder card_designs.card_notice card_designs.design card_designs.job
    card_designs.photo_request devices.adapter_access devices.adapter_event event.reimbursement event.stage_form
    event.stage_milestone event.stage_warning events.answer_date events.application events.application_stage
    events.attendance events.broadcast events.certificate events.certificate_signature events.contributor
    events.crew events.feedback_survey events.gallery events.invite_update events.join_followup events.judging
    events.lifecycle events.linked_booking_notice events.linked_loan_notice events.mentor_help events.order
    events.pay_window events.prize_payout events.prize_step events.reminder events.removal
    events.role_assignment events.rsvp_deadline events.submission events.team events.team_invite
    events.ticket_resend events.ticket_transfer_accepted finance.event_payout hardware.loan_reminder
    hardware.outcome hardware.pickup_reminder hardware.renewal hardware.request hardware.waitlist
    integrations.invitation inventory.watch machines.access_grant machines.certification
    machines.guest_certification machines.job machines.operator_authority machines.service machines.session
    machines.supervised_session maintenance.repair_borrower maintenance.repair_closed maintenance.room_outage
    makerspaces.subdomain members.capability members.details_needed members.guardian_consent members.lost_found
    members.profile_open
    membership.application membership.broadcast membership.erasure membership.guest_pass membership.lifecycle
    membership.data_export
    membership.renewal_desk membership.term membership.vouch operations.report_ready payments.document
    payments.donations payments.l5 payments.ledger payments.price_drop payments.refund_case presence.expiry
    reminder.application_waiting reminder.grace_ending reminder.payment_pending shop.order
""".split())
#: Sent to staff only.
STAFF_ONLY = frozenset("""
    accounts.authority_summary backup.space_restore bookings.hours_bank devices.state_edge
    encryption.key_job event.reimbursement.queue events.attendance_reply events.collaboration
    events.linked_booking_change events.linked_venue_outage finance.event_payout.review hardware.charge
    hardware.fee_waiver hardware.problem_report inventory.threshold machines.certification_summary
    machines.consumable_low machines.downtime machines.maintenance machines.procurement maintenance.incident
    maintenance.issue_report maintenance.machine_outage maintenance.subject_schedule membership.day_pass
    notification.test operations.email_failure operations.stock_transfer operations.stocktake
    platform.hosting_invoice shop.stock tenant_migration.selfhost_move warranty.expiry
""".split())
#: ``(source kind, audience)`` whose text is staff text although the audience is the person's own. A digest joins
#: notices of both sorts; each of them is stored on its own row too.
STAFF_TEXT = frozenset({
    ("bookings.grant_alert", "member"),
    ("bookings.outcome", "member"),
    ("events.approval_digest", "member"),
    ("events.certificate_batch", "member"),
    ("events.grant_staff", "member"),
    ("events.linked_booking_change_grant", "member"),
    ("events.linked_booking_notice_grant", "member"),
    ("events.linked_venue_outage_grant", "member"),
    ("maintenance.incident_action", "requester"),
    ("maintenance.work_order", "requester"),
    ("notification.digest", "member"),
    ("notification.digest", "requester"),
    ("operations.attention", "member"),
})
#: Categories of the kinds above: an older inbox row holds no source kind, so there it stays in doubt.
MIXED_FEATURES = frozenset({"api_access", "bookings", "events", "maintenance"})


def written_for(audience, source_kind):
    own = audience in OWN_AUDIENCES and source_kind in OWN_TEXT and (source_kind, audience) not in STAFF_TEXT
    return RECIPIENT if own else STAFF


def own_envelope_text(envelope):
    """True when the text was surely written for the recipient. Rows from before the column go by their source."""
    if envelope.written_for:
        return envelope.written_for == RECIPIENT
    return written_for(envelope.audience, envelope.source_kind) == RECIPIENT


def own_inbox_text(row):
    if row.written_for:
        return row.written_for == RECIPIENT
    return row.audience == "member" and row.feature not in MIXED_FEATURES

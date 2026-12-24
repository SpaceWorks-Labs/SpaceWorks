"""Second people on a row that a person's own export holds, and the rows they get only a part of (decision 2256).

``PEOPLE`` names every column of an exported row that points at or names somebody and is not the path to its owner.
``STAFF`` and ``OTHER`` columns are written as a role when they hold somebody else; ``YOURSELF`` columns are the
owner's own contact details or membership. ``PARTS`` lists second owners: a guardian, a sponsor or the reporter of an
incident gets the columns named here, never the rest of the row, which is about somebody else.
"""

from .subject_people_table import by_link

STAFF, OTHER, YOURSELF = "staff", "another person", "yourself"

PEOPLE = by_link({
    OTHER: """
        event_reimbursements.ClaimAppeal:submitted_by event_reimbursements.ClaimRevision:submitted_by
        events.HackathonTeamMember:creator events.StageFormResponseRevision:submitted_by
        machines.SupervisedUse:instructor
        makerspaces.GuestPass:sponsor_membership makerspaces.ProjectInvite:invited_by makerspaces.VolunteerHourEntry:submitted_by""",
    STAFF: """
        accounts.PlatformPiiAccessGrant:actor apiclients.ApiKeyRequest:resolved_by bookings.BookingCheckInEvent:actor
        bookings.BookingDepartureEvent:actor bookings.BookingIssue:resolved_by
        bookings.BookingOrganizationLink:created_by bookings.BookingSpaceStaffGrant:granted_by,revoked_by
        boxes.BoxScan:actor boxes.QrScanEvent:actor devices.PrinterJob:processed_by
        event_reimbursements.ClaimAttendanceAttestation:actor event_reimbursements.ClaimDecision:actor
        event_reimbursements.GrantAward:issued_by event_reimbursements.GrantRequest:distance_verified_by,reviewed_by
        events.EventAttendanceCertificate:revoked_by events.EventCheckInEvent:actor
        events.EventCheckInListScan:actor,undone_by events.EventContributorRequirementCompletion:verified_by
        events.EventCrewMember:decided_by events.EventIdCard:revoked_by events.EventRoleAnswerRevision:actor
        events.EventRoleAssignment:approved_by events.EventShiftAttendance:actor events.EventShiftSignup:approved_by
        events.EventSpeaker:assigned_by,removed_by events.EventStaffGrant:granted_by,revoked_by
        events.EventStageMilestone:published_by events.EventVenueFee:updated_by
        events.HackathonParticipantAsset:uploaded_by events.HackathonPrizeClaim:verified_by
        events.HackathonPrizePayout:recorded_by events.HackathonPrizeShare:proposed_by
        events.HackathonTeamException:approved_by events.PeoplesChoiceVote:voided_by
        events.SponsorResumeConsentHistory:actor events.StageFormAssignment:cancelled_by,extended_by,reassigned_by
        forms_quiz.QuizAttempt:graded_by hardware_requests.HardwareRequest:accepted_by,closed_by,issued_by
        hardware_requests.PublicProblemReport:resolved_by hardware_requests.RequesterAccountability:created_by
        hardware_requests.ReturnEvent:actor hosting_requests.HostingRequest:decided_by
        integrations.NotificationRecipient:created_by machines.CertificationGrant:granted_by,revoked_by
        machines.GuestCertificationGrant:granted_by,revoked_by machines.MachineAccessGrant:granted_by,revoked_by
        machines.MachineOperator:assigned_by machines.MachineServiceRequest:accepted_by,handled_by
        machines.MachineSession:started_by,stopped_by machines.MachineSessionAmendment:actor
        machines.MachineUsageEntry:logged_by machines.ServiceRequestConsumption:created_by
        machines.SupervisedParticipant:added_by maintenance.Incident:triaged_by
        makerspaces.GuardianConsent:recorded_by,revoked_by makerspaces.GuestPass:issued_by,revoked_by
        makerspaces.ImportedMember:created_by makerspaces.LostFoundItem:logged_by,resolved_by
        makerspaces.MakerspaceMembership:activated_by,revoked_by,verified_by,witnessed_by
        makerspaces.MembershipAdditionalRole:assigned_by makerspaces.MembershipErasureRequest:decided_by
        makerspaces.MembershipFreeze:created_by,resumed_by makerspaces.MembershipRecord:updated_by
        makerspaces.MembershipRequest:approved_by,decided_by,invited_by,requested_by
        makerspaces.MembershipTerm:created_by makerspaces.MembershipTermStatusEvent:actor
        makerspaces.MembershipTitleAssignment:assigned_by makerspaces.MinorProfile:recorded_by
        makerspaces.ModuleSettingsGrant:granted_by,revoked_by
        makerspaces.ShowcaseHide:hidden_by makerspaces.VolunteerCredit:created_by
        makerspaces.VolunteerHourEntry:reviewed_by organizations.OrganizationMembership:created_by
        payments.Donation:created_by payments.DonationPledge:created_by payments.EventPayeeRevision:verified_by
        payments.EventPayoutEntry:recorded_by payments.ManualSettlement:recorded_by payments.Payment:created_by
        payments.PaymentClaim:decided_by payments.PaymentDocument:issued_by payments.PriceDiscount:created_by
        payments.Refund:created_by payments.RefundCase:decided_by,requested_by presence.PresenceSession:ended_by
        shop.ShopOrder:created_by""",
    YOURSELF: """
        accounts.KnownDevice:user accounts.KnownNetwork:user accounts.SecurityAlert:previous_email
        accounts.WebAuthnCredential:user
        bookings.Booking:email,phone events.EventAttendanceCertificate:recipient_name events.EventIdCard:printed_name
        events.EventMemberPresentation:selected_membership events.EventOrderSeat:attendee_email
        events.EventRegistration:email,phone
        hardware_requests.HardwareRequest:requester_contact_email,requester_contact_phone,requester_name
        id_programmes.IdProgrammeCard:email integrations.EmailLog:to_email integrations.MessagingConsent:phone_e164
        machines.MachineServiceRequest:contact_email,contact_phone,requester_name
        machines.MachineUsageEntry:contact_email,contact_phone,requester_name
        machines.ServiceRequestFile:owner_user_id maintenance.IssueReport:reporter_email,reporter_name
        maintenance.TechnicianContact:email,phone makerspaces.GuestPass:converted_membership
        makerspaces.ImportedMember:email,phone makerspaces.MemberCard:printed_name
        makerspaces.MembershipRequest:invite_email
        payments.Donation:donor_email,donor_name payments.DonationPledge:donor_email,donor_name
        presence.PresenceSession:membership shop.ShopOrder:guest_email,guest_name""",
})
ROLE_OF = {
    "borrower": "borrower", "buyer": "buyer", "collected_by": "collector", "guardian_user": "guardian", "holder": "guest",
    "instructor": "instructor", "involved_user": "person involved", "reporter": "reporter", "requester": "requester",
    "sponsor": "sponsor", "sponsor_membership": "sponsor", "sponsor_user": "sponsor", "voucher": "vouching member",
}

# ``{model: {path to the person: the only columns they get}}``. A path that is not here gives the whole row.
PARTS = {
    "maintenance.Incident": {
        # The reporter keeps their own words. The person involved and a sponsor learn what happened to whom, and when.
        "reporter": "id makerspace kind severity status title description location occurred_at reporter created_at",
        "involved_user": "id makerspace kind severity status occurred_at involved_user closed_at created_at",
        "sponsor_user": "id makerspace kind status occurred_at sponsor_user",
    },
    "makerspaces.MinorProfile": {
        "guardian_user": "id makerspace guardian_user guardian_name guardian_email guardian_phone created_at"},
    "makerspaces.GuardianConsent": {
        "guardian_user": "id makerspace terms terms_version method signed_name guardian_user signed_at valid_until "
                         "revoked_at"},
    "makerspaces.MembershipVouch": {"voucher": "id makerspace voucher created_at expires_at"},
    "makerspaces.GuestPass": {
        "sponsor": "id makerspace kind status valid_from valid_until pass_date sponsor created_at"},
    "machines.MachineServiceRequest": {
        "requester": "id makerspace requester title description source_link status created_at",
        "collected_by": "id makerspace status collected_by collected_by_name collected_at"},
    "inventory.EquipmentProposalReceipt": {"creator": "id makerspace creator outcome_kind created_at"},
    "shop.ShopOrder": {"collected_by": "id makerspace status collected_by collected_at"},
    "events.ApplicationReviewConflict": {"reviewer": "id event reviewer reason_code created_at"},
}


def _is_theirs(row, path, subject_ids):
    *steps, last = path.split("__")
    for step in steps:
        row = getattr(row, step)
        if row is None:
            return False
    return getattr(row, f"{last}_id") in subject_ids


def allowed_columns(label, row, subject_ids):
    """The columns this person may have of this row; ``None`` means all of them."""
    parts = PARTS.get(label)
    if not parts or getattr(row, "by_own_address", False):
        return None
    from .subject_selectors import SUBJECT_PATHS
    if any(_is_theirs(row, path, subject_ids) for path in SUBJECT_PATHS[label] if path not in parts):
        return None
    return {name for path, names in parts.items() if _is_theirs(row, path, subject_ids) for name in names.split()}


def person_or_role(label, row, field, value, subject_ids):
    """The person's own id, or the role of somebody else. Other values pass unchanged."""
    if value is None or not field.is_relation:
        return value
    related = field.related_model._meta.label
    if related == "makerspaces.MakerspaceMembership" and (label, field.name) in PEOPLE:
        person = getattr(row, field.name).user_id
    elif related == "accounts.User":
        person = value
    else:
        return value
    if person in subject_ids:
        return value
    return ROLE_OF.get(field.name) or (STAFF if PEOPLE.get((label, field.name)) == STAFF else OTHER)

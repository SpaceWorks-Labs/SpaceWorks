"""What account deletion does with every kind of row that holds personal data (decision 2025).

One rule: the purge blanks names, e-mails, phones, addresses, free text and images. A row stays, with its text, only
for money, tax or a legal duty, or because the database refuses to change it.

* ``SCRUBBED``: blanked here, by ``scrub_catalogued`` from ``account_purge_scrub.scrub_tenant``.
* ``ELSEWHERE``: removed or blanked by the named code.
* ``KEPT``: stays, with the reason. ``docs/privacy-account-deletion.md`` tells people the same.

``tests/accounts/test_erasure_catalog.py`` fails when a model that holds personal data is in none of the three. It
uses the export's own list of what belongs to a person, so what is exported and what is erased cannot drift apart.
Only name columns the database lets us update: one refused row rolls back the whole space.
"""

from typing import NamedTuple

from django.db.models import Q

DELETED = "Deleted member"


class Blank(NamedTuple):
    owners: tuple        # paths from the row to the account it is about
    values: dict         # column -> blank value; "{pk}" is filled in for columns that must stay unique
    space: str = "makerspace"
    only: dict = {}


_EVENT = "event__makerspace"
_KEEPS_NO_RECEIPT = {"wants_tax_receipt": False}  # a tax receipt needs the name, never the e-mail address

SCRUBBED = {
    # Lending, rooms, machines, repairs
    "hardware_requests.HardwareRequest": (Blank(("requester",), {"requested_for": ""}),),
    "machines.MachineServiceRequest": (
        Blank(("member",), {"description": "", "member_note": "", "urgent_reason": ""}),),
    "machines.CertificationGrant": (Blank(("membership__user",), {"notes": ""}, "membership__makerspace"),),
    "machines.GuestCertificationGrant": (Blank(("user",), {"notes": ""}),),
    "machines.MachineAccessGrant": (Blank(("member",), {"note": ""}),),
    "machines.SupervisedUse": (Blank(("user",), {"note": ""}, "session__makerspace"),),
    "maintenance.Incident": (Blank(("involved_user",), {"involved_note": ""}),),
    "maintenance.IssueReport": (Blank(("reporter",), {"reporter_name": "", "reporter_email": ""}),),
    "maintenance.TechnicianContact": (Blank(("person",), {
        "name": DELETED, "email": "", "phone": "", "telegram_handle": "", "telegram_chat_id": "", "notes": "",
        "telegram_opted_in_at": None, "whatsapp_opted_in_at": None, "sms_opted_in_at": None,
        "opt_in_digest": ""}),),
    # Events
    "events.EventCrewMember": (Blank(("member",), {"answers": "{}", "dietary": "", "show_publicly": False}),),
    "events.EventRoleAssignment": (Blank(("member",), {
        "application_notes": "", "answers": "{}", "skills": [], "availability": [], "display_on_page": False},
        _EVENT),),
    "events.MentorProfile": (Blank(("assignment__member",), {"affiliation": "", "skills": [], "availability": []},
                                   _EVENT),),
    "events.EventHelpRequest": (Blank(("raised_by",), {"summary": ""}, _EVENT),),
    "events.EventAttendanceReply": (Blank(("registration__member",), {"note": ""}),),
    "events.EventOrderSeat": (Blank(("registration__member",), {"attendee_email": ""}),),
    "events.EventTicketTransfer": (Blank(("from_member", "accepted_by"), {"to_email": ""}),),
    "events.EventSpeaker": (Blank(("user",), {"display_name": DELETED}),),
    "events.HackathonApplication": (Blank(("member",), {
        "answers_snapshot": "{}", "profile_snapshot": "{}", "admission_draft": "{}"}, _EVENT),),
    "events.HackathonFinderProfile": (Blank(("member",), {"intro": "", "skills": [], "opted_in": False}, _EVENT),),
    "events.StageFormResponse": (Blank(("owner_member",), {"answers_snapshot": "{}"}, _EVENT),),
    # Membership
    "forms_quiz.QuizAttempt": (Blank(("membership__user",), {"answers": ""}),),
    "makerspaces.LostFoundItem": (Blank(("claim_requested_by",), {"claim_note": ""}),
                                  Blank(("claimed_by",), {"claimed_by_name": ""})),
    "makerspaces.MembershipErasureRequest": (Blank(("membership__user", "holder"), {"member_note": "", "decision_note": ""}),),
    "makerspaces.MembershipFreeze": (Blank(("membership__user",), {"reason": ""}, "membership__makerspace"),),
    "makerspaces.PendingImportedMembership": (
        Blank(("adopted_membership__user",), {"email": "deleted+{pk}@invalid.invalid"}),),
    "makerspaces.ShowcaseHide": (Blank(("membership__user",), {"reason": ""}),),
    "makerspaces.VolunteerHourEntry": (Blank(("member",), {"description": "", "review_note": ""}),),
    # An address they typed for a guest; an address typed for them goes when its day ends (guest_pass_sweeps).
    "makerspaces.GuestPassInvite": (Blank(("invited_by",), {"email": ""}),),
    "makerspaces.GuestPass": (Blank(("holder",), {"revoked_reason": ""}),),
    "apiclients.ApiKeyRequest": (Blank(("requester",), {"reason": ""}),),
    # Money: the amount and the row stay; a name is kept only where a tax receipt needs it.
    "payments.Donation": (Blank(("donor",), {"donor_note": "", "donor_email": ""}),
                          Blank(("donor",), {"donor_name": ""}, only=_KEEPS_NO_RECEIPT)),
    "payments.DonationPledge": (Blank(("donor",), {"donor_email": ""}),
                                Blank(("donor",), {"donor_name": ""}, only=_KEEPS_NO_RECEIPT)),
    "shop.ShopOrder": (Blank(("buyer",), {"guest_name": "", "guest_email": ""}),),
}

_ELSEWHERE = {
    "accounts/account_purge_scrub.py scrub_tenant": """bookings.Booking events.EventRegistration
        integrations.EmailLog integrations.PushDeliveryAttempt makerspaces.InvitationRequest makerspaces.MemberProfile
        makerspaces.MemberProject makerspaces.MembershipRequest makerspaces.MinorProfile
        makerspaces.ProfileTimelineEntry notifications.MemberPushDelivery notifications.NotificationInboxRow""",
    "accounts/account_purge.py _finish_global": """accounts.EmailVerificationChallenge accounts.KnownDevice
        accounts.PhoneVerificationChallenge accounts.SecurityAlert accounts.SocialIdentity accounts.User
        accounts.WebAuthnCredential apiclients.OAuthConsent apiclients.PersonalAccessToken""",
    "makerspaces/membership_erasure.py erase_space_records":
        "makerspaces.ImportedMember makerspaces.MembershipRecord",
    "member_answers/purge.py": "member_answers.MemberAnswer",
    "makerspaces/application_files_erase.py": "makerspaces.MembershipApplicationFile",
    "card_designs/erasure.py": """card_designs.CardHolderExtras card_designs.StaffCard events.EventIdCard
        id_programmes.IdProgrammeCard makerspaces.MemberCard""",
    "events/profile_photos/purge_scope.py": "events.EventMemberPresentation",
    "integrations/messaging/purge.py purge_user": """integrations.MessagingConsent integrations.MessagingDelivery
        integrations.NotificationDelivery integrations.NotificationEndpoint integrations.NotificationEndpointChallenge
        integrations.NotificationEnvelope""",
    "hosting_requests/retention.py, 90 days after the decision": "hosting_requests.HostingRequest",
    "its own file retention": """events.HackathonParticipantAsset events.StageFormAsset events.SubmissionAsset evidence.EvidencePhoto
        evidence.EvidenceObjectRetentionState machines.ServiceRequestFile""",
}

_KEPT = {
    "Money, tax and payout records, and the evidence a claim or refund was decided on.": """
        bookings.BookingOrganizationLink event_reimbursements.ClaimAppeal
        event_reimbursements.ClaimAttendanceAttestation event_reimbursements.ClaimDecision
        event_reimbursements.ClaimLine event_reimbursements.ClaimLineDecision
        event_reimbursements.ClaimScreeningReview event_reimbursements.GrantAward event_reimbursements.GrantRequest
        event_reimbursements.ReimbursementClaim events.EventOrder events.EventOrderLine events.HackathonPrizeClaim
        machines.MachineSession machines.MachineSessionAmendment machines.ServiceRequestConsumption
        machines.ServiceRequestConsumableUsage
        makerspaces.VolunteerCredit payments.DonorTaxDetail payments.EventPayeeReview payments.EventPayeeRevision
        payments.EventPayoutObligation payments.EventPayoutObligationRevision payments.FinanceAttachment
        payments.Payment payments.PaymentClaim payments.PaymentDispute payments.PaymentDocument payments.PayoutHold payments.PriceDiscount
        payments.ReceiptAllocationOverride payments.Refund payments.RefundCase shop.ShopOrderLine""",
    "Signed or issued to prove something later; the database refuses any change.": """
        events.EventAttendanceCertificate events.EventFeedbackResponse makerspaces.GuardianConsent
        makerspaces.MembershipTermStatusEvent""",
    "Append-only history of an event and its judging; the database refuses any change.": """
        events.AdmissionStageReview events.ApplicationReview events.EventContributionHoursEntry
        events.EventHelpAction events.EventHelpComment events.EventRequirementOverride events.EventRoleAnswerRevision
        events.EventShiftAttendanceCorrection events.GalleryConsentRevision
        events.HackathonApplicationAnswerRevision
        events.JudgePairwiseComparison events.JudgeScore events.JudgingReason events.MentorRoundCheckin
        events.OfficeHoursChange events.StageFormResponseRevision events.SubmissionSnapshot events.TeamComment""",
    "Handover evidence: who had an item, and its state when it came back.": """
        bookings.BookingDepartureEvent hardware_requests.HardwareRequestItem hardware_requests.PublicToolLoan
        hardware_requests.RequesterAccountability hardware_requests.ReturnEvent machines.MachineUsageEntry""",
    "Replay receipts: they hold what was asked for, as numbers, and stop it from being done twice.": """
        events.EventBookingDecision inventory.EquipmentConsumablePlan inventory.EquipmentConsumableUseReceipt
        inventory.EquipmentKitAllocation inventory.EquipmentProposalReceipt""",
    "It describes a thing, not the person; staff need it to keep equipment safe.": """
        bookings.BookingIssue devices.PrinterJob hardware_requests.PublicProblemReport""",
    "Work of a team or decisions of the staff; shared with other people.": """
        events.EventCertificateSignatory events.HackathonSubmission
        events.MentorConflict events.MentorImportPreview events.MentorRoundLock events.StageFormAssignment
        events.SubmissionIntegrityFlag makerspaces.MakerspaceMembership""",
    "The encrypted birth date behind a submitted age answer; it goes with the event's own records, a draft at once.":
        "events.EventAnswerDerivation",
    "Permissions, keys and settings, ended when the account closed; no contact details or free text about the person.":
        """accounts.DeviceGrant bookings.BookingSpaceStaffGrant events.EventStaffGrant
        notifications.NotificationPreference operations.SavedView
        organizations.OrganizationMembership""",
    "Messages a space sent to many people.":
        "bookings.BookingBroadcast events.EventBroadcast notifications.MemberBroadcast",
    "Contact details of a business or of the space itself.": """integrations.PlatformEmailSettings
        makerspaces.Makerspace makerspaces.MembershipPlan organizations.Organization payments.Sponsor
        procurement.Vendor warranty.Warranty""",
    "Proof of which platform operator opened personal data, whose, and why.": "accounts.PlatformPiiAccessGrant",
    "Which imported account became which; the space move's own evidence.": "tenant_migration.ImportIdentityDecision",
}

ELSEWHERE = {label: where for where, labels in _ELSEWHERE.items() for label in labels.split()}
KEPT = {label: reason for reason, labels in _KEPT.items() for label in labels.split()}


def scrub_catalogued(user, makerspace_id, *, typed=None):
    """Blank every ``SCRUBBED`` row of ``user`` in one space. The caller holds the space and its PII fence.

    ``typed`` holds the rows made without signing in under an address they proved: they follow the same rules.
    """
    from apps.accounts.account_deletion_discovery import _model
    from apps.backup.capture_managers import every_row
    for label, rules in SCRUBBED.items():
        model = _model(label)
        if model is None:  # a removed module has no table
            continue
        for rule in rules:
            theirs = Q(pk__in=(typed or {}).get(label, ()))
            for path in rule.owners:
                theirs |= Q(**{path: user})
            rows = every_row(model).filter(theirs, **{f"{rule.space}_id": makerspace_id}, **rule.only)
            for row in rows.order_by("pk"):
                for column, value in rule.values.items():
                    setattr(row, column, value.replace("{pk}", str(row.pk)) if isinstance(value, str) else value)
                row.save(update_fields=list(rule.values))

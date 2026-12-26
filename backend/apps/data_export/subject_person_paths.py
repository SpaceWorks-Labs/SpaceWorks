"""Where a person's own rows are, for the kinds added by the 2026-12 audit (decision 2216).

``PATHS`` extends ``subject_selectors.SUBJECT_PATHS``: the path from a row to the account it is about. It says who
the row belongs to, never who typed it. ``OWN_ROWS`` covers rows that are deliberately in no tenant dataset but are
still the person's own; only the columns named here are copied. What is left out, and why, is in
``subject_left_out``; its guard fails the build when a model with a person in it is in neither place.
"""

from typing import NamedTuple

PATHS = {
    # Shop, donations and money
    "shop.ShopOrder": ("buyer",),
    "shop.ShopOrderLine": ("order__buyer",),
    "payments.Donation": ("donor",),
    "payments.DonationPledge": ("donor",),
    "payments.PaymentClaim": ("claimant",),
    "payments.PaymentDocument": ("payment__member",),
    "payments.PriceDiscount": ("member",),
    "payments.EventPayoutObligation": ("owner_member",),
    "payments.EventPayoutEntry": ("obligation__owner_member",),
    "payments.EventPayeeRevision": ("owner",),
    "payments.FinanceAttachment": ("owner_member",),
    "payments.PaymentDispute": ("payment__member",),
    # Events: tickets, work, hackathons
    "events.EventOrder": ("buyer",),
    "events.EventOrderLine": ("order__buyer",),
    "events.EventOrderSeat": ("registration__member",),  # the seat's own guest, not whoever paid for the table
    "events.EventTicketTransfer": ("from_member", "accepted_by"),
    "events.EventVenueFee": ("payer",),
    "events.EventCheckInListScan": ("registration__member",),
    "events.EventBroadcastDelivery": ("recipient",),
    "events.EventCertificateSignatory": ("member",),
    "events.EventCrewMember": ("member",),
    "events.EventMemberPresentation": ("member",),
    "events.EventRoleAssignment": ("member",),
    "events.EventRoleAnswerRevision": ("assignment__member",),
    "events.EventShiftSignup": ("member",),
    "events.EventShiftAttendance": ("signup__member",),
    "events.EventStageMilestone": ("member",),
    "events.EventHelpRequest": ("raised_by",),
    "events.EventHelpComment": ("author",),
    "events.OfficeHoursBooking": ("booked_by",),
    "events.HackathonApplication": ("member",),
    "events.HackathonFinderProfile": ("member",),
    "events.HackathonParticipantAsset": ("member",),
    "events.HackathonPrizePayout": ("recipient",),
    "events.HackathonPrizeShare": ("member",),
    "events.HackathonTeamException": ("member",),
    "events.HackathonTeamMember": ("member",),
    "events.JudgeConflict": ("member",),
    "events.ParticipantSponsorResumeConsent": ("member",),
    "events.PeoplesChoiceVote": ("voter",),
    "events.StageFormAssignment": ("owner_member",),
    "events.StageFormAsset": ("owner_member",),
    "events.StageFormResponse": ("owner_member",),
    "events.StageFormResponseRevision": ("response__owner_member",),
    "events.TeamComment": ("author",),
    "events.EventAttendanceReply": ("registration__member",),
    "events.EventContributionHours": ("signup__member",),
    "events.EventMemberCard": ("presentation__member",),
    "events.MentorProfile": ("assignment__member",),
    "events.MentorConflict": ("mentor__member",),
    "events.HackathonApplicationAnswerRevision": ("application__member",),
    "events.ApplicationDecision": ("application__member",),
    "events.HackathonPrizeClaim": ("share__member",),
    "events.GalleryConsentRevision": ("actor",),
    "events.SponsorResumeConsentHistory": ("consent__member",),
    "events.SubmissionAsset": ("uploaded_by",),
    "event_reimbursements.GrantRequest": ("member",),
    "event_reimbursements.GrantAward": ("request__member",),
    "event_reimbursements.ReimbursementClaim": ("member",),
    "event_reimbursements.ClaimRevision": ("claim__member",),
    "event_reimbursements.ClaimAppeal": ("claim__member",),
    "event_reimbursements.ClaimDecision": ("claim__member",),
    "event_reimbursements.ClaimAttendanceAttestation": ("owner_member",),
    "event_reimbursements.ClaimLine": ("revision__claim__member",),
    "event_reimbursements.ClaimLineDecision": ("decision__claim__member",),
    # Lending, rooms, machines, repairs
    "hardware_requests.LoanWaitlistEntry": ("user",),
    "inventory.EquipmentConsumableUseReceipt": ("creator",),
    "bookings.BookingBroadcastDelivery": ("recipient",),
    "machines.MachineSession": ("member",),
    "machines.MachineSessionAmendment": ("member",),
    "maintenance.IssueReport": ("reporter",),
    "machines.ServiceRequestConsumableUsage": ("service_request__member",),
    "maintenance.TechnicianContact": ("person",),
    "maintenance.TechnicianCoverage": ("contact__person",),
    # Membership and the person's staff standing in this space
    "makerspaces.ImportedMember": ("membership__user",),
    "makerspaces.ImportedMemberUnit": ("imported__membership__user",),
    "makerspaces.MembershipRequestUnit": ("request__user",),
    "makerspaces.MembershipAdditionalRole": ("membership__user",),
    "makerspaces.MembershipConsent": ("membership__user",),
    "makerspaces.MembershipErasureRequest": ("membership__user", "holder"),
    "makerspaces.MembershipRecord": ("membership__user",),
    "makerspaces.MembershipSummaryOptOut": ("user",),
    "makerspaces.MembershipTermStatusEvent": ("membership__user",),
    "makerspaces.MembershipTitleAssignment": ("membership__user",),
    "makerspaces.MembershipUnit": ("membership__user",),
    "makerspaces.ModuleSettingsGrant": ("grantee",),
    "makerspaces.ShowcaseHide": ("membership__user",),
    "makerspaces.StaffUnitScope": ("membership__user",),
    "member_answers.MemberDetailsReminder": ("membership__user",),
    "groupings.MembershipGroupingValue": ("membership__user",),
    "groupings.RequestGroupingValue": ("request__user",),
    "integrations.RecipientCategoryScope": ("recipient__user",),
    "integrations.RecipientMachineScope": ("recipient__user",),
    "integrations.RecipientMachineTypeScope": ("recipient__user",),
    "groupings.StaffGroupingScope": ("membership__user",),
    "machines.MembershipMachineScope": ("membership__user",),
    "machines.MembershipMachineTypeScope": ("membership__user",),
    "card_designs.StaffCard": ("membership__user",),
}

# A row with no person column of its own, reached through a row that has one: (owner model, owner path, key to it).
REACHED_THROUGH = {
    "payments.DonorTaxDetail": (("payments.Donation", "donor", "tax_detail"),
                                ("payments.DonationPledge", "donor", "tax_detail")),
}


class OwnRows(NamedTuple):
    paths: tuple
    fields: tuple
    makerspace: str = "makerspace"  # "" = belongs to the account, so it is in every space's export of the person


OWN_ROWS = {
    "accounts.DeviceGrant": OwnRows(
        ("user",), ("platform", "app_id", "login_method", "status", "last_used_at", "revoked_at", "created_at"), ""),
    # Who opened this person's data, when and why. ``opened_by`` is a role: see ``own_value``.
    "accounts.PlatformPiiAccessGrant": OwnRows(
        ("subject",), ("makerspace_id", "opened_by", "opened_at", "expires_at", "closed_at", "reason"), ""),
    "accounts.SecurityAlert": OwnRows(
        ("user",), ("kind", "network_label", "ua_label", "previous_email", "sent_at", "used_at"), ""),
    "accounts.SocialIdentity": OwnRows(("user",), ("provider", "created_at", "updated_at"), ""),
    "apiclients.OAuthConsent": OwnRows(("user",), ("application_id", "scopes", "granted_at"), ""),
    "apiclients.PersonalAccessToken": OwnRows(
        ("user",), ("name", "scopes", "created_at", "expires_at", "last_used_at", "revoked_at")),
    "bookings.BookingOrganizationLink": OwnRows(("billed_member",), ("booking_id", "organization_name", "created_at")),
    "bookings.BookingSpaceStaffGrant": OwnRows(("user",), ("space_id", "permissions", "created_at", "revoked_at")),
    # The emergency contact is another person, so only the holder's own fields are copied.
    "card_designs.CardHolderExtras": OwnRows(
        ("member_card__membership__user", "programme_card__user", "event_card__person",
         "event_card__registration__member", "staff_card__membership__user"),
        ("blood_group", "consent_at", "consent_version", "updated_at")),
    "devices.AdapterAccessLog": OwnRows(
        ("member",), ("device_id", "credential_type", "allowed", "reason", "offline", "created_at")),
    "events.EventContributorRequirementCompletion": OwnRows(("member",), ("event_id", "kind", "created_at")),
    "events.EventSpeaker": OwnRows(
        ("user",), ("event_id", "display_name", "linked_via", "grants_check_in", "claimed_at", "removed_at",
                    "created_at")),
    "events.EventStaffGrant": OwnRows(
        ("user",), ("event_id", "series_id", "role_label", "permissions", "created_at", "revoked_at")),
    "events.MentorAttentionPreference": OwnRows(("member",), ("event_id", "muted_until")),
    # The body can hold a one-time code or link, and a staff mail can name someone else.
    "integrations.EmailLog": OwnRows(
        ("recipient",), ("to_email", "feature", "event", "status", "created_at", "sent_at", "bounced_at", "complained_at")),
    "hosting_requests.HostingRequest": OwnRows(("invited_by",), ("status", "invite_note", "created_at"), ""),
    "inventory.InventoryWatch": OwnRows(("user",), ("product_id", "created_at", "ready_at", "notified_at")),
    "makerspaces.PendingImportedMembership": OwnRows(
        ("adopted_membership__user",),
        ("email", "archived_role_label", "status", "verified_at", "activated_at", "revoked_at", "waiver_accepted_at",
         "waiver_version_accepted", "witnessed_at", "witnessed_waiver_version", "receives_notifications", "can_refer",
         "can_verify", "created_at", "adopted_at")),
    "makerspaces.ProjectInvite": OwnRows(("user",), ("project_id", "created_at"), ""),
    "makerspaces.PublicHandleRedirect": OwnRows(("user",), ("handle", "released_at", "expires_at"), ""),
    "notifications.NotificationInboxRow": OwnRows(
        ("user",), ("feature", "event", "audience", "written_for", "title", "summary", "link", "read_at",
                    "snoozed_until", "archived_on", "created_at")),
    "organizations.OrganizationLeaveReceipt": OwnRows(("actor",), ("organization_id", "created_at"), ""),
    "organizations.OrganizationMembership": OwnRows(
        ("user",), ("organization_id", "granted_actions", "governance_actions", "status", "created_at"), ""),
    "tenant_migration.ImportIdentityDecision": OwnRows(
        ("target_user",), ("identity_resolution", "membership_disposition", "grant_staff_roles", "created_at"), "job__target_makerspace"),
}
PRIVACY_WINDOW = "accounts.PlatformPiiAccessGrant"


def own_value(label, row, name):
    """One value of an ``OWN_ROWS`` record. Staff of the platform are a role, never a name."""
    if label == PRIVACY_WINDOW and name == "opened_by":
        return "platform staff"
    if label == PRIVACY_WINDOW and name == "reason" and row.subject_id is None:
        return "The data of the whole space was opened. The written reason can name other people."
    return getattr(row, name)


def reached_through_ids(label, ids):
    """Primary keys of ``label`` rows that belong to the person through another row."""
    from django.apps import apps

    from apps.backup.capture_managers import every_row
    found = set()
    for owner, path, key in REACHED_THROUGH[label]:
        found.update(every_row(apps.get_model(owner)).filter(
            **{f"{path}_id__in": ids, f"{key}__isnull": False}).values_list(f"{key}_id", flat=True))
    return found


def own_rows(user, makerspace_id):
    """``(label, rows, fields)`` for every installed ``OWN_ROWS`` model."""
    from django.apps import apps
    from django.db.models import Q

    from apps.accounts.staff_identity import actor_ids_for
    from apps.backup.capture_managers import every_row
    ids = actor_ids_for(user)
    for label, spec in OWN_ROWS.items():
        try:
            model = apps.get_model(label)
        except LookupError:  # a removed module has no table to read
            continue
        own = Q()
        for path in spec.paths:
            own |= Q(**{f"{path}_id__in": ids})
        if label == PRIVACY_WINDOW:
            own |= Q(subject__isnull=True, makerspace_id=makerspace_id)  # the whole space was open, so this person too
        rows = every_row(model).filter(own)
        if spec.makerspace:
            rows = rows.filter(**{f"{spec.makerspace}_id": makerspace_id})
        yield label, rows.order_by("pk"), spec.fields

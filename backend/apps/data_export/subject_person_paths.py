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
    "event_reimbursements.GrantRequest": ("member",),
    "event_reimbursements.GrantAward": ("request__member",),
    "event_reimbursements.ReimbursementClaim": ("member",),
    "event_reimbursements.ClaimRevision": ("claim__member",),
    "event_reimbursements.ClaimAppeal": ("claim__member",),
    "event_reimbursements.ClaimDecision": ("claim__member",),
    "event_reimbursements.ClaimAttendanceAttestation": ("owner_member",),
    # Lending, rooms, machines, repairs
    "hardware_requests.LoanWaitlistEntry": ("user",),
    "inventory.EquipmentConsumableUseReceipt": ("creator",),
    "bookings.BookingBroadcastDelivery": ("recipient",),
    "machines.MachineSession": ("member",),
    "machines.MachineSessionAmendment": ("member",),
    "maintenance.IssueReport": ("reporter",),
    "maintenance.TechnicianContact": ("person",),
    # Membership and the person's staff standing in this space
    "makerspaces.ImportedMember": ("membership__user",),
    "makerspaces.MembershipAdditionalRole": ("membership__user",),
    "makerspaces.MembershipConsent": ("membership__user",),
    "makerspaces.MembershipErasureRequest": ("membership__user",),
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
        ("user",), ("platform", "app_id", "status", "last_used_at", "revoked_at", "created_at"), ""),
    "accounts.SecurityAlert": OwnRows(("user",), ("kind", "network_label", "ua_label", "sent_at"), ""),
    "accounts.SocialIdentity": OwnRows(("user",), ("provider", "created_at", "updated_at"), ""),
    "apiclients.OAuthConsent": OwnRows(("user",), ("application_id", "scopes", "granted_at"), ""),
    "apiclients.PersonalAccessToken": OwnRows(
        ("user",), ("name", "scopes", "created_at", "expires_at", "last_used_at", "revoked_at")),
    "bookings.BookingOrganizationLink": OwnRows(("billed_member",), ("booking_id", "organization_name", "created_at")),
    "bookings.BookingSpaceStaffGrant": OwnRows(("user",), ("permissions", "created_at", "revoked_at")),
    # The emergency contact is another person, so only the holder's own fields are copied.
    "card_designs.CardHolderExtras": OwnRows(
        ("member_card__membership__user", "programme_card__user", "event_card__person",
         "event_card__registration__member", "staff_card__membership__user"),
        ("blood_group", "consent_at", "consent_version", "updated_at")),
    "devices.AdapterAccessLog": OwnRows(
        ("member",), ("device_id", "credential_type", "allowed", "reason", "offline", "created_at")),
    "events.EventContributorRequirementCompletion": OwnRows(("member",), ("event_id", "kind", "created_at")),
    "events.EventSpeaker": OwnRows(
        ("user",), ("event_id", "display_name", "linked_via", "claimed_at", "removed_at", "created_at")),
    "events.EventStaffGrant": OwnRows(("user",), ("permissions", "created_at", "revoked_at")),
    "events.MentorAttentionPreference": OwnRows(("member",), ("event_id", "muted_until")),
    # The body can hold a one-time code or link, and a staff mail can name someone else.
    "integrations.EmailLog": OwnRows(("recipient",), ("to_email", "feature", "event", "status", "created_at", "sent_at")),
    "inventory.InventoryWatch": OwnRows(("user",), ("product_id", "created_at", "ready_at", "notified_at")),
    "makerspaces.PublicHandleRedirect": OwnRows(("user",), ("handle", "released_at", "expires_at"), ""),
    "notifications.NotificationInboxRow": OwnRows(
        ("user",), ("feature", "event", "read_at", "snoozed_until", "archived_on", "created_at")),
    "organizations.OrganizationMembership": OwnRows(
        ("user",), ("organization_id", "granted_actions", "governance_actions", "status", "created_at"), ""),
}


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
        rows = every_row(model).filter(own)
        if spec.makerspace:
            rows = rows.filter(**{f"{spec.makerspace}_id": makerspace_id})
        yield label, rows.order_by("pk"), spec.fields

"""Every kind of row that holds an e-mail address: whose it is when it names no account (decisions 2287, 2334).

* ``ADDRESS_ONLY``: a person can make or be given such a row without signing in; then only the address says whose it
  is. ``address_records`` drives the deletion preview, the purge, its search for spaces and the data export from it.
* ``ELSEWHERE``: the same rule, applied by the named code.
* ``NOT_BY_ADDRESS``: an address there does not make the row a person's own, with the reason.

``tests/accounts/test_address_table.py`` fails when a model that holds an address is in none of the three.
"""

from typing import NamedTuple

from django.db.models import Q

from apps.hardware_requests.constants import ACTIVE_LOAN_STATUSES


class ByAddress(NamedTuple):
    account: str                   # path to the account it names; a row that names one is never matched by address
    address: str                   # column with the typed address
    count: str = ""                # name in the deletion preview; "" = the database keeps the row unchanged
    space: str = "makerspace"
    shared: bool = False           # rows without an account carry the space's own nameless requester instead of null
    extra: Q = Q()
    unfinished: Q | None = None    # equipment still out: blocks deletion, and the purge leaves the borrower on it
    proof: str = ""                # column that says the address was proven; without it a loan out does not block


ADDRESS_ONLY = {
    "payments.Donation": ByAddress("donor", "donor_email", "donations"),
    "payments.DonationPledge": ByAddress("donor", "donor_email", "pledges"),
    "shop.ShopOrder": ByAddress("buyer", "guest_email", "shop_orders"),
    "maintenance.IssueReport": ByAddress("reporter", "reporter_email", "issue_reports"),
    "events.EventRegistration": ByAddress("member", "email", "registrations", "event__makerspace"),
    # An order always names its buyer; a place in it that nobody claimed names only the address it was given to.
    "events.EventOrderSeat": ByAddress("registration__member", "attendee_email", "ticket_places",
                                       extra=Q(registration__isnull=True)),
    "bookings.Booking": ByAddress("member", "email", "bookings", "space__makerspace"),
    "machines.MachineServiceRequest": ByAddress("member", "contact_email", "machine_jobs", shared=True),
    # Jobs that staff wrote down with a typed contact. The usage ledger is append-only, so they are exported only.
    "machines.MachineUsageEntry": ByAddress("member", "contact_email", space="machine__makerspace",
                                            extra=Q(service_request__isnull=True)),
    "hardware_requests.HardwareRequest": ByAddress(
        "requester", "requester_contact_email", "hardware_requests", shared=True,
        unfinished=Q(status__in=ACTIVE_LOAN_STATUSES), proof="requester_contact_verified"),
}

ELSEWHERE = {
    "makerspaces.InvitationRequest": "accounts/account_purge_scrub.py _invitation_requests",
    "integrations.EmailLog": "accounts/account_purge_scrub.py scrub_email_logs",
    "operations.ReportSchedule": "accounts/repeating_ends.py end_repeating",
}

_NOT_BY_ADDRESS = {
    "It belongs to an account and goes with it.": """accounts.EmailVerificationChallenge
        accounts.PasswordResetEnvelope accounts.SecurityAlert accounts.User""",
    "A card that staff issued; it goes with the account it names.": "id_programmes.IdProgrammeCard",
    "Somebody else typed it to invite or describe a person who has done nothing yet; it is that sender's or the "
    "space's record, and it ends by its own date or with the account that takes it up.": """accounts.StaffInvitation
        events.EventTicketTransfer maintenance.TechnicianContact makerspaces.GuestPassInvite
        makerspaces.ImportedMember makerspaces.MembershipRequest makerspaces.PendingImportedMembership""",
    "The guardian's contact in a child's record; it goes with the guardian's account.": "makerspaces.MinorProfile",
    "Deleted 90 days after the decision, whoever sent it.": "hosting_requests.HostingRequest",
    "The address of a business, a space or the platform.": """integrations.OrganizationEmailSender
        integrations.PlatformEmailSettings makerspaces.Makerspace organizations.Organization payments.Sponsor
        procurement.Vendor""",
    "Which imported account became which; the space move's own evidence.": "tenant_migration.ImportIdentityDecision",
    "Delivery state of an announcement, by account.": "space_controls.PlatformAnnouncement",
}
NOT_BY_ADDRESS = {label: reason for reason, labels in _NOT_BY_ADDRESS.items() for label in labels.split()}

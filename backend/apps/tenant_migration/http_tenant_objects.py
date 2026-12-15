"""Tenant selectors whose ownership is not in the origin or API-client registry."""


# URL capture, model label, indexed field and owner field. Optional apps are named
# by label so resolving the URLconf does not import tombstoned domains.
OBJECT_TARGETS = {
    "admin-api-client": ("pk", "apiclients.ApiClient", "pk", "makerspace_id"),
    "admin-api-client-rotate-secret": ("pk", "apiclients.ApiClient", "pk", "makerspace_id"),
    "admin-backup-download-url": ("archive_id", "backup.BackupArchive", "pk", "makerspace_id"),
    "admin-machine-required-quiz": ("pk", "machines.Machine", "pk", "makerspace_id"),
    **dict.fromkeys(("membership-invitation-claim", "membership-invitation-claim-legacy",
                     "membership-request-resubmit"),
                    ("pk", "makerspaces.MembershipRequest", "pk", "makerspace_id")),
    **dict.fromkeys(("member-card-job", "member-card-job-result"),
                    ("pk", "card_designs.CardJob", "pk", "makerspace_id")),
    **dict.fromkeys(("wallet-apple-pass", "wallet-apple-registration"),
                    ("serial", "card_designs.WalletPass", "serial", "makerspace_id")),
    **dict.fromkeys(("kiosk-station-session", "event-check-in-station-session", "event-check-in-station-roster",
                     "event-check-in-station-sync", "event-check-in-station-badge",
                     "event-check-in-station-badge-receipts"),
                    ("public_token", "makerspaces.StationCredential", "public_token", "station__makerspace_id")),
    **dict.fromkeys(("member-adapter-artifacts", "member-adapter-detections", "member-adapter-watch-start"),
                    ("request_id", "machines.MachineServiceRequest", "pk", "makerspace_id")),
    "member-event-registration-ticket": ("pk", "events.EventRegistration", "pk", "event__makerspace_id"),
    **dict.fromkeys(("member-shop-order", "member-shop-order-cancel"),
                    ("pk", "shop.ShopOrder", "pk", "makerspace_id")),
    "request-status": ("public_token", "hardware_requests.HardwareRequest", "public_token", "makerspace_id"),
    "public-card-verification": ("token", "card_designs.CardVerifyToken", "token", "makerspace_id"),
    "auth-access-token-revoke": ("pk", "apiclients.PersonalAccessToken", "pk", "makerspace_id"),
    "auth-connected-app-revoke": ("application_id", "apiclients.OAuthAppRegistration", "application_id", "makerspace_id"),
    "public-event-feedback": ("public_token", "events.Event", "public_token", "makerspace_id"),
}

HOLDER_TARGETS = frozenset("""
member-card-download member-card-email member-card-face member-card-font member-card-holder-photo
member-card-photo-accept member-card-photo-cleanup member-card-photo-cutout member-card-photo-discard
member-card-rotate-link member-card-settings member-card-wallet
""".split())


# Body/query selectors reuse DRF's parser, before authentication and dispatch. A
# selector's value maps through the same row the handler uses for ownership.
BODY_TARGETS = {
    "auth-claim-redeem": ("makerspace_slug",),
    "auth-staff-invitation-accept": ("makerspace_slug",),
    "auth-access-tokens": ("makerspace",),
    "admin-api-key-requests": ("makerspace",),
    "member-messaging-consent": ("makerspace",),
    "device-staff-grant": ("makerspace",),
    "member-issues": ("makerspace_id", "makerspace_slug"),
    "member-issue-photo-upload": ("makerspace_id", "makerspace_slug"),
    **dict.fromkeys(("admin-users-booking-managers", "admin-users-event-managers", "admin-users-handover",
                     "admin-users-inventory-managers", "admin-users-machine-managers", "admin-users-space-managers"),
                    ("makerspace_id",)),
}

BODY_OBJECT_TARGETS = {
    "device-event-grant": ("event_id", "events.Event", "pk", "makerspace_id"),
    "member-id-programme-invite-accept": ("card", "id_programmes.IdProgrammeCard", "pk", "makerspace_id"),
}

BODY_TOKENS = {
    "booking-staff-invite-redeem": ("bookings.BookingSpaceStaffGrantInvite", "bookings", "makerspace_id"),
    "event-staff-invite-redeem": ("events.EventStaffGrantInvite", "events", "makerspace_id"),
    "member-event-speaker-claim": ("events.EventSpeaker", "events.speaker", "event__makerspace_id"),
}

PATH_TOKENS = {
    "member-ticket-claim": ("events.EventOrderSeat", "claim_token_digest", "event__makerspace_id"),
    "member-ticket-transfer-accept": ("events.EventTicketTransfer", "token_digest", "registration__event__makerspace_id"),
    "public-technician-opt-in": ("maintenance.TechnicianContact", "opt_in_digest", "makerspace_id"),
}

PROGRAMME_SLUG_ROUTES = frozenset({
    "public-id-programme", "public-id-programme-join", "public-id-programme-prefill",
    "public-id-programme-join-photo",
})

# The authenticated bulk view resolves visibility before obtaining tenant locks.
BULK_ROUTES = frozenset({
    "admin-bulk-bookings", "admin-bulk-event-registrations", "admin-bulk-requests",
})

QUERY_TARGETS = {
    "admin-api-key-requests": ("makerspace",),
    "admin-audit-logs": ("makerspace",),
    "admin-membership-requests": ("makerspace_id",),
    "admin-memberships-roster": ("makerspace_id",),
    "admin-needs-fix-shelf": ("makerspace",),
    "admin-search": ("makerspace_id",),
    "admin-accessible-booking-spaces": ("makerspace_id",),
    "admin-accessible-events": ("makerspace_id",),
    "events-programme-admin-space-insights": ("makerspace",),
    "ledger-aggregate": ("makerspace",),
    "ledger-export-aggregate": ("makerspace",),
    "member-issue-loan-items": ("makerspace",),
    "member-messaging": ("makerspace_id",),
    "member-shop-orders": ("makerspace_id",),
}

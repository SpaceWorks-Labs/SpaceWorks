"""Addresses with an id that the object walk does not build an object for, each by name with its reason.

A new route with an id is red until it is either walked or named here.
"""
GLOBAL = "the tenant registry declares that this address belongs to no space (platform, organization, account)"
SECRET = "the address is a secret bearer token, not an id that can be guessed or enumerated"
DEVICE = "only a paired device's credential reaches it; no person or personal token does"
COMMAND = "the id in the address is a command word, not an object"
PERSON = "the address names a person or a handle, which belongs to no space"

REASONS = {
    **{name: SECRET for name in (
        "admin-card-verification-staff backup-archive-download data-export-download member-ticket-claim "
        "member-ticket-transfer-accept notification-media one-click-unsubscribe pay-link pay-link-checkout "
        "pay-link-claim public-donation-checkout public-donation-claim public-pledge-manage "
        "public-technician-opt-in space-display-state wallet-guest-pass-download").split()},
    **{name: COMMAND for name in "admin-bulk-bookings admin-bulk-event-registrations admin-bulk-requests".split()},
    **{name: PERSON for name in (
        "admin-user-reset-password public-page-handle public-profile public-profile-activity public-profile-events "
        "public-profile-github public-profile-projects events-programme-admin-organization-insights "
        "admin-oauth-app public-event-short-code").split()},
}

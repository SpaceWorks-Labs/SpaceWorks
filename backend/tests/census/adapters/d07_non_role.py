"""Routes that `delegated_routes.route_class` files under a staff class but that no tenant role decides (decision 1064).

`route_class` is the product's SURFACE registry (which session surface may reach a route); it does not say a tenant action
gates the handler, and changing it would change runtime permissions, so the product stays untouched. The role census
(`test_role_matrix_census_D07`) asks "what does each catalogue role get from the action matrix", which is a meaningless
question for a route whose credential is a token, a station session, a one-time invitation, the caller's own account, or a
platform-only gate. Those routes are listed here, each with the REASON read from its view, and
`test_non_role_census_D07.py` proves the premise over HTTP: the eleven staff-role actors (every catalogue role but
`member`) receive the SAME answer from the live route, so no tenant action is consulted, and the anonymous caller's answer
matches the credential kind.

kinds
* `public`        - AllowAny, nothing to authenticate (a public bootstrap; a hosted-IdP code exchange whose one-time
                    token and browser nonce are the credential);
* `token`         - AllowAny with no authenticators; the URL token is the credential (maintenance calendar feed);
* `own_account`   - IsAuthenticated, acts on the caller's own account with a one-time invitation token or provider token;
* `station`       - IsAuthenticated by a Kiosk Station session (cookie + CSRF + operator lease header), not by a role;
* `platform_gate` - a custom permission (superadmin or the recovery principal); no tenant role holds either.
"""
PUBLIC, TOKEN, OWN_ACCOUNT, STATION, PLATFORM_GATE = "public", "token", "own_account", "station", "platform_gate"
ANONYMOUS_OPEN = frozenset({PUBLIC, TOKEN})  # an anonymous caller reaches the handler (its own refusal, not 401)

NON_ROLE_ROUTES = {
    "social-hosted-exchange": (PUBLIC, "HostedIdpExchangeView: AllowAny; the one-time hosted token and browser nonce are "
                               "the credential, login_ip_guard throttles it"),
    "social-hosted-link": (OWN_ACCOUNT, "HostedIdpLinkView: IsAuthenticated; links a provider identity to the caller's own "
                           "member account (staff, device grants and sessionless tokens are refused by the view)"),
    "backup-recovery-state": (PLATFORM_GATE, "RecoveryStateView: IsSuperadminOrRecoveryPrincipal "
                              "(backup.recovery.can_read_recovery_state); no tenant role confers either"),
    "booking-staff-invite-redeem": (OWN_ACCOUNT, "BookingStaffInviteRedeemView: IsAuthenticated; redeems a single-use "
                                    "invitation token for the caller's own account"),
    "event-staff-invite-redeem": (OWN_ACCOUNT, "EventStaffInviteRedeemView: IsAuthenticated; redeems a single-use "
                                  "invitation token for the caller's own account"),
    "auth-organization-invitation-redeem": (OWN_ACCOUNT, "OrganizationInvitationRedeemView: IsAuthenticated; redeems a "
                                            "single-use organization invitation token for the caller's own account"),
    "tenant-bootstrap": (PUBLIC, "BootstrapView: AllowAny; resolves the frontend tenant from Origin/host and returns "
                         "frontend-safe configuration"),
    "maintenance-feed-calendar": (TOKEN, "MaintenanceFeedCalendarView: AllowAny, authentication_classes=[]; the URL "
                                  "raw_token resolves the feed owner"),
    "kiosk-station-operator-lease": (STATION, "KioskOperatorLeaseView: IsAuthenticated + live Station session cookie; "
                                     "the lease binds the signed-in operator to that session"),
    "kiosk-station-evidence-prepare": (STATION, "KioskEvidencePrepareView: Station session + operator lease header; the "
                                       "lease's allowed actions, not a role, decide"),
    "kiosk-station-command-online": (STATION, "KioskOnlineCommandView: Station session + operator lease header"),
    "payment-document-download": (OWN_ACCOUNT, "DocumentDownloadView: IsAuthenticated; the credential is a signed, user-bound, "
                                  "five-minute download token (`document_delivery.download_path`, issued by the member or staff "
                                  "grant route), checked against the caller's own id before the document is read"),
    "kiosk-station-work-package": (STATION, "KioskWorkPackageView: Station session + operator lease header"),
}


def is_non_role(op):
    return op.bare_name in NON_ROLE_ROUTES

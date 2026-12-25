"""API routes whose request addresses platform, account, or cross-space data."""


def _routes(names, reason):
    return dict.fromkeys(names.split(), reason)


NON_TENANT = {
    **_routes("""
        api-redoc-ui health readiness metrics internal-tls-check live public-config
        browser-alert-key browser-firebase-global-may-resume backup-recovery-state
        cron-return-reminders tick admin-organization-review-queue admin-makerspaces
        admin-event-host-options admin-event-partner-makerspaces admin-organization-directory
        admin-machine-service-report admin-backup-schedule admin-backup-destination
        admin-backup-destination-probe admin-backup-destination-push admin-backup-destination-retire
        admin-backup-destination-uploads admin-backup-destinations admin-deployment-backups
        admin-restore-decision admin-restore-operation admin-restore-operations
        user-restrict user-restore-access
        admin-platform-account-disable admin-platform-account-enable admin-platform-account-reset-two-step
        admin-platform-accounts admin-platform-admins admin-platform-announcement
        admin-platform-announcement-cancel admin-platform-announcement-retry-email admin-platform-announcements
        admin-platform-api-key-request-approve admin-platform-api-key-request-reject admin-platform-api-key-requests
        admin-platform-archive-request-approve admin-platform-archive-request-decline admin-platform-archive-requests
        admin-platform-attestation-settings admin-platform-backup-settings admin-platform-dashboard
        admin-platform-email-settings admin-platform-email-test admin-platform-hosting-billing-settings admin-platform-hosting-invoice-payment
        admin-platform-hosting-invoice-void admin-platform-hosting-invoice-extra-refund admin-platform-hosting-invoices admin-platform-hosting-plan
        admin-platform-hosting-plans admin-platform-hosting-request admin-platform-hosting-request-approve
        admin-platform-hosting-request-changes admin-platform-hosting-request-reject admin-platform-hosting-requests
        admin-platform-hosting-request-resend-link
        admin-platform-hosting-switch admin-platform-image-adapter admin-platform-image-adapter-test
        admin-platform-inbox admin-platform-ip-block-unblock admin-platform-ip-blocks admin-platform-ip-rule
        admin-platform-ip-rules admin-platform-legal-page admin-platform-limit-defaults admin-platform-login-methods
        admin-platform-mobile-readiness admin-platform-module-defaults admin-platform-native-app
        admin-platform-native-apps admin-platform-oidc-provider admin-platform-oidc-providers
        admin-platform-payment-settings admin-platform-problems admin-platform-push-settings
        admin-platform-push-settings-test admin-platform-queues admin-platform-request-limit
        admin-platform-request-limits admin-platform-restore-drill-settings admin-platform-restore-drills
        admin-platform-search admin-platform-selfhost-moves admin-platform-sms-settings
        admin-platform-sms-settings-test admin-platform-social-auth-settings admin-platform-space-health
        admin-platform-space-limits-bulk admin-platform-subdomain-request-approve
        admin-platform-subdomain-request-reject admin-platform-subdomain-requests
        admin-platform-wallet-credentials admin-platform-whatsapp-settings admin-platform-whatsapp-settings-test
        platform-analytics platform-analytics-makerspaces platform-overview platform-overview-export
        admin-platform-analytics admin-platform-analytics-connection admin-platform-analytics-embed
        admin-platform-analytics-login admin-platform-analytics-login-rotate admin-platform-grafana
        admin-platform-grafana-bundle admin-platform-grafana-connection admin-platform-grafana-embed
        admin-platform-grafana-render admin-platform-grafana-test admin-platform-grafana-token
        tenant-migration-deployment-identity tenant-migration-import-archive-chunk
        tenant-migration-import-archive-complete tenant-migration-import-decisions tenant-migration-import-detail
        tenant-migration-moves tenant-migration-move-receipt tenant-migration-target-receipt
        tenant-migration-import-run tenant-migration-import-upload-start tenant-migration-import-verification
        tenant-migration-imports tenant-migration-pairings tenant-migration-target-abort
        tenant-migration-target-activate admin-backup-archive-rehydrate
        admin-platform-selfhost-move-approve admin-platform-selfhost-move-reject
        admin-platform-selfhost-move-export admin-platform-selfhost-move-discard admin-platform-selfhost-move-download-url
    """, "Platform operations, reports or governance, with their own access checks."),
    **_routes("""
        admin-space-restore admin-space-restore-confirm admin-space-restore-abort selfhost-move-download
    """, "Platform recovery and export delivery, authorized independently of the source being restored or moved."),
    **_routes("""
        auth-account-merge-cancel auth-account-merge-confirm auth-account-merge-passkey-options
        auth-account-merge-preview auth-account-merge-prove auth-account-merge-resend auth-account-merge-start
        auth-access-token-scopes auth-connected-apps auth-passkeys device-grant-detail device-grants
        auth-organization-invitation-redeem social-provider-detail social-providers
        oauth2_provider:authorize oauth2_provider:token oauth2_provider:revoke-token
        oauth2_provider:introspect oauth2_provider:oidc-connect-discovery-info oauth2_provider:jwks-info
        oauth2_provider:user-info push-device-detail push-device-list-create
    """, "Account or protocol credentials, authenticated by the account or protocol itself."),
    **_routes("""
        handle-check profile-by-account member-global-profile member-global-profile-achievement-detail
        member-global-profile-achievements member-global-profile-handle member-global-profile-image
        member-global-profile-project-import member-global-profile-timeline member-global-profile-timeline-detail
        member-profile-photo member-profile-photo-content member-project member-project-banner
        member-project-block member-project-gallery member-project-gallery-image member-project-invite
        member-project-notices member-project-pending-invite member-project-pending-invites
        member-project-teammate member-project-teammate-search member-project-teammates
        member-projects
    """, "Profile and project state belongs to the person's account."),
    **_routes("""
        member-archived-payments member-shop-orders membership-invitations my-memberships member-cards
        wallet-apple-log wallet-apple-serials admin-organized-event-attendance admin-organized-event-list
        analytics-aggregate ledger-aggregate ledger-export-aggregate report-catalog-aggregate report-export-aggregate
        platform-notices website-discover website-discover-organizers public-legal-page
    """, "Cross-space collection or discovery, with per-row visibility rules."),
    **_routes("""
        report-export-estimate-aggregate report-export-job-aggregate report-export-job-detail-aggregate
        report-export-job-download-aggregate report-export-job-ticket-aggregate
    """, "Platform-only aggregate report reads and deployment-local file jobs."),
    "public-hosting-request-resend-confirmation": "Platform hosting confirmation, addressed by a pre-provisioning token.",
    **_routes("""
        admin-organization-detail admin-organization-invitation-revoke admin-organization-invitations
        admin-organization-links admin-organization-list admin-organization-member-rollup
        admin-organization-membership-detail admin-organization-memberships admin-organization-resubmit
        admin-organization-review admin-organization-hosting-invitation-cancel admin-organization-hosting-invitations
        admin-organization-email-sender admin-organization-member-card-design admin-organization-id-programmes
        admin-organization-hours-bank organization-analytics
    """, "Organization governance addresses an organization, which may operate across spaces."),
    **_routes("""
        stripe-webhook razorpay-webhook stripe-connect-callback stripe-connect-webhook
        managed-hosting-stripe-webhook managed-hosting-razorpay-webhook
    """, "Provider settlement or platform account protocol, admitted by verified provider proof."),
}

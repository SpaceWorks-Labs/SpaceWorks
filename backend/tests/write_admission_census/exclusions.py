"""Review exclusions per mounted route and verb, including signed ingress proofs."""

from dataclasses import dataclass

from apps.tenant_migration.gate_policy import HTTP_EXEMPTIONS


REASONS = frozenset({
    "no_tenant_write", "platform_only", "unauthenticated_public_ingress_tested_elsewhere", "webhook_ack_only",
})


@dataclass(frozen=True)
class Exclusion:
    reason: str
    detail: str
    test: str | None = None


# These are the account-only HTTP exceptions whose method and ownership were reviewed.
# The full HTTP exemption registry also contains tenant lifecycle and provider writers.
ACCOUNT_POSTS = """
auth-account-restore-email auth-account-restore-phone auth-account-restore-social-start
auth-account-restore-social-complete auth-organizations-self-service auth-reauth auth-reauth-social-start
auth-reauth-social-complete auth-reauth-social-factor auth-reauth-phone-start auth-reauth-phone-confirm
auth-reauth-enrollment-email auth-reauth-enrollment-confirm auth-login auth-mfa auth-mfa-enroll
auth-mfa-confirm auth-mfa-verify auth-mfa-recovery auth-mfa-disable auth-passkeys-register-options
auth-passkeys-register-verify auth-passkeys-authenticate-options auth-passkeys-authenticate-verify
auth-mfa-passkey-options auth-reauth-passkey-options auth-reauth-passkey auth-login-code-resend
auth-security-alerts-not-me auth-email-change auth-email-change-confirm auth-refresh auth-logout auth-logout-all auth-change-password auth-forgot-password
auth-reset-password auth-member-sign-up auth-email-verification-resend auth-email-verification-confirm
auth-phone-login-start auth-phone-login-confirm auth-phone-link-start auth-phone-link-confirm
social-nonce social-google social-apple social-oidc social-oidc-browser-start social-oidc-browser-callback
social-github-browser-start social-github-browser-callback social-github-link-start social-oidc-link-start
social-link-callback social-hosted-exchange social-hosted-link device-attestation-challenge device-login
device-passkey-options device-passkey-login social-github-device-start social-github-device device-refresh device-logout
""".split()


def platform(detail):
    return Exclusion("platform_only", detail)


def ingress(detail, test):
    return Exclusion("unauthenticated_public_ingress_tested_elsewhere", detail, test)


EXCLUSIONS = {
    ("space-display-register", "POST"): platform(
        "Creates and expires only unclaimed display screens with a null makerspace; the staff claim is a separate route."),
    ("browser-firebase-may-resume", "POST"): Exclusion(
        "no_tenant_write", "Checks whether the caller owns an active registration for the supplied installation epoch."),
    ("browser-firebase-global-may-resume", "POST"): Exclusion(
        "no_tenant_write", "Checks whether an active account owns the supplied installation epoch."),
    ("member-event-order-quote", "POST"): Exclusion(
        "no_tenant_write", "Computes prices and seat availability without holding seats, spending codes or creating an order."),
    ("public-event-ticket-shop", "POST"): Exclusion(
        "no_tenant_write", "Projects the ticket catalogue unlocked by the supplied codes without consuming any uses."),
    ("public-hosting-invitation-resolve", "POST"): Exclusion(
        "no_tenant_write", "Looks up the live invitation and projects its preview without redeeming or modifying it."),
    ("admin-platform-limit-defaults", "PUT"): platform(
        "Updates the deployment default limit map and global audit; leaves per-space plans and overrides untouched."),
    ("admin-platform-restore-drill-settings", "PATCH"): platform(
        "Changes the platform backup singleton's schedule and notice settings and records a global audit."),
    ("admin-platform-image-adapter-test", "POST"): platform(
        "Performs a health check using the platform image adapter and records the result on its singleton and global audit."),
    ("admin-platform-sms-settings-test", "POST"): platform(
        "Sends one test message using deployment SMS credentials and records a global provider-test audit."),
    ("admin-platform-push-settings-test", "POST"): platform(
        "Checks the deployment FCM or APNs credentials and records a global provider-test audit."),
    ("admin-platform-whatsapp-settings-test", "POST"): platform(
        "Checks the deployment WhatsApp phone ID with Meta and records a global provider-test audit."),
    ("stocktake-resolve-scan", "POST"): Exclusion(
        "no_tenant_write", "Resolves the count target without recording a scan or a count."),
    ("makerspace-public-page-preview", "POST"): Exclusion(
        "no_tenant_write", "Validates and renders an in-memory draft without saving the document or a revision."),
    ("organization-public-page-preview", "POST"): Exclusion(
        "no_tenant_write", "Validates and renders an in-memory organization draft without saving a revision."),
    ("pricing-quote", "POST"): Exclusion(
        "no_tenant_write", "Computes a quote digest without recording a charge or reserving capacity."),
    ("evidence-retention-preview", "POST"): Exclusion(
        "no_tenant_write", "Counts and samples retention candidates without expiring evidence or deleting objects."),
    ("member-saved-details-prefill", "POST"): Exclusion(
        "no_tenant_write", "Resolves the caller's form revision and projects existing saved details without applying answers."),
    ("admin-platform-push-settings", "PATCH"): platform("Edits the deployment's push configuration singleton."),
    ("admin-platform-firebase-web-settings", "PATCH"): platform("Edits the deployment's Firebase browser configuration."),
    ("admin-platform-backup-settings", "PATCH"): platform("Edits the deployment's backup configuration singleton."),
    ("admin-platform-payment-settings", "PATCH"): platform("Edits the deployment's Stripe Connect configuration."),
    ("admin-platform-email-settings", "PATCH"): platform("Edits the deployment's mail delivery configuration."),
    ("admin-platform-email-test", "POST"): platform("Sends one test message to the signed-in superadmin's own address."),
    ("admin-platform-social-auth-settings", "PATCH"): platform("Edits the deployment's social sign-in configuration."),
    ("admin-platform-attestation-settings", "PATCH"): platform("Edits the deployment's mobile attestation configuration."),
    ("admin-platform-sms-settings", "PATCH"): platform("Edits the deployment's SMS credentials and sender configuration."),
    ("admin-platform-whatsapp-settings", "PATCH"): platform("Edits the deployment's WhatsApp credentials and sender configuration."),
    ("admin-platform-login-methods", "PATCH"): platform("Edits the deployment's sign-in method switches."),
    ("admin-platform-native-apps", "POST"): platform("Creates a deployment-wide application identity and allowlist entry."),
    ("admin-platform-native-app", "PATCH"): platform("Edits a deployment-wide application identity and allowlist entry."),
    ("admin-platform-oidc-providers", "POST"): platform("Registers a deployment-wide OIDC provider."),
    ("admin-platform-oidc-provider", "PATCH"): platform("Edits a deployment-wide OIDC provider."),
    ("admin-platform-wallet-credentials", "PATCH"): platform("Edits the deployment's wallet signing configuration."),
    ("admin-platform-image-adapter", "PATCH"): platform("Edits the deployment's image adapter configuration."),
    ("admin-platform-legal-page", "PUT"): platform("Replaces a deployment-wide legal page."),
    ("admin-platform-legal-page", "DELETE"): platform("Deletes a deployment-wide legal page."),
    ("admin-platform-ip-rules", "POST"): platform("Creates a deployment-wide IP access rule."),
    ("admin-platform-ip-rule", "PATCH"): platform("Edits a deployment-wide IP access rule."),
    ("admin-platform-ip-rule", "DELETE"): platform("Deletes a deployment-wide IP access rule."),
    ("admin-platform-ip-block-unblock", "POST"): platform("Clears a deployment-wide IP security block."),
    ("admin-platform-analytics-connection", "PATCH"): platform("Edits the platform Metabase connection."),
    ("admin-platform-analytics-login", "POST"): platform("Provisions the platform analytics database login."),
    ("admin-platform-analytics-login", "DELETE"): platform("Drops the platform analytics database login."),
    ("admin-platform-analytics-login-rotate", "POST"): platform("Rotates the platform analytics database login."),
    ("admin-platform-grafana-connection", "PATCH"): platform("Edits the platform Grafana connection."),
    ("admin-platform-grafana-token", "POST"): platform("Stores the platform Grafana service account token."),
    ("admin-platform-grafana-token", "DELETE"): platform("Revokes the platform Grafana service account token."),
    ("admin-platform-grafana-test", "POST"): platform("Probes the platform Grafana connection and audits the result globally."),
    ("admin-platform-telemetry", "PATCH"): platform("Edits deployment-wide public web analytics settings."),
    ("admin-platform-chat-templates", "POST"): platform("Creates a deployment-level chat template default."),
    ("admin-platform-chat-template", "PATCH"): platform("Edits a deployment-level chat template default."),
    ("admin-platform-chat-template", "DELETE"): platform("Deletes a deployment-level chat template default."),
    ("member-saved-detail-detail", "PUT"): platform("Edits one encrypted record in the account owner's vault."),
    ("member-saved-detail-detail", "DELETE"): platform("Erases one encrypted record in the account owner's vault."),
    ("member-saved-resume-create", "POST"): platform("Reserves an upload in the account owner's resume vault."),
    ("member-saved-resume-complete", "POST"): platform("Completes staging of the account owner's resume asset."),
    ("member-saved-resume-detail", "DELETE"): platform("Queues deletion of an owned resume asset from the account vault."),
    ("member-saved-details-export-create", "POST"): platform("Queues an export of account-owned saved details and assets."),
    ("auth-me", "PATCH"): platform(HTTP_EXEMPTIONS["auth-me"]),
    ("auth-device-detail", "DELETE"): platform(HTTP_EXEMPTIONS["auth-device-detail"]),
    ("auth-phone-unlink", "DELETE"): platform(HTTP_EXEMPTIONS["auth-phone-unlink"]),
    ("auth-passkey-detail", "PATCH"): platform(HTTP_EXEMPTIONS["auth-passkey-detail"]),
    ("auth-passkey-detail", "DELETE"): platform(HTTP_EXEMPTIONS["auth-passkey-detail"]),
    **{(name, "POST"): platform(HTTP_EXEMPTIONS[name]) for name in ACCOUNT_POSTS},
    ("stripe-webhook", "POST"): ingress(
        "Signature-authenticated Stripe settlement, including idempotent redelivery.",
        "tests/census/test_webhooks_census_D02.py::test_stripe_redelivery_is_an_exact_noop_after_one_real_settlement"),
    ("razorpay-webhook", "POST"): ingress(
        "Signature-authenticated Razorpay settlement, including idempotent redelivery.",
        "tests/census/test_webhooks_census_D02.py::test_razorpay_redelivery_is_an_exact_noop_after_one_real_settlement"),
    ("stripe-connect-webhook", "POST"): ingress(
        "Signature-authenticated Stripe merchant deauthorization.",
        "tests/census/test_provider_webhooks_census_D02.py::test_stripe_connect_deauthorization_redelivery_applies_once"),
    ("managed-hosting-stripe-webhook", "POST"): ingress(
        "Signature-authenticated Stripe settlement of a hosting invoice.",
        "tests/census/test_provider_webhooks_census_D02.py::test_managed_hosting_stripe_redelivery_settles_the_invoice_once"),
    ("managed-hosting-razorpay-webhook", "POST"): ingress(
        "Signature-authenticated Razorpay settlement of a hosting invoice.",
        "tests/census/test_provider_webhooks_census_D02.py::test_managed_hosting_razorpay_redelivery_settles_the_invoice_once"),
    ("telegram-webhook", "POST"): ingress(
        "Secret-authenticated private account-link proof writes through the notification proof service.",
        "tests/census/test_webhooks_census_D02.py::test_telegram_private_start_redelivery_links_the_account_exactly_once"),
    ("whatsapp-meta-webhook", "POST"): ingress(
        "Meta-signed STOP delivery must remain durable while a space is frozen.",
        "tests/p2_wa_meta/test_webhook.py::test_stop_is_accepted_and_protected_while_the_source_gate_is_closed"),
    ("whatsapp-twilio-inbound", "POST"): ingress(
        "Twilio-signed WhatsApp inbound messages use durable ingress receipts.",
        "tests/census/test_provider_webhooks_census_D02.py::test_whatsapp_twilio_redelivery_keeps_one_ingress_receipt"),
    ("whatsapp-twilio-status", "POST"): ingress(
        "Twilio-signed WhatsApp status delivery remains authenticated after its delivery was removed.",
        "tests/census/test_provider_webhooks_census_D02.py::test_whatsapp_twilio_redelivery_keeps_one_ingress_receipt[status]"),
    ("email-bounce-webhook", "POST"): ingress(
        "HMAC-authenticated bounce or complaint records one suppression and receipt across retries.",
        "tests/census/test_webhooks_census_D02.py::test_email_provider_event_redelivery_does_not_duplicate_suppression_or_audit"),
    ("device-enrollment-challenge", "POST"): ingress(
        "The enrollment token admits the challenge, and a frozen tenant refuses before it is stamped.",
        "tests/devices/test_gates.py::test_closed_source_gate_refuses_staff_and_enrollment_writes"),
    ("device-enrollment-complete", "POST"): ingress(
        "The signed enrollment completion has a dedicated freeze refusal before it consumes the token.",
        "tests/devices/test_gates.py::test_closed_source_gate_refuses_valid_completion_without_consuming_enrollment"),
    ("messaging-twilio-inbound", "POST"): ingress(
        "Tenant Twilio sender authenticates the inbound envelope independently of user sessions.",
        "tests/messaging/test_space_webhooks_gm2c.py::test_a_space_with_its_own_twilio_sender_takes_its_signed_status_and_inbound_callbacks"),
    ("one-click-unsubscribe", "POST"): ingress(
        "Signed recipient token authorizes a single opt-out operation.",
        "tests/notifications/test_unsubscribe_body_shape_1450.py::test_one_click_still_disables_the_preference"),
    ("notification-slack-inbound", "POST"): Exclusion(
        "webhook_ack_only", "Authenticates Slack and returns its challenge or an acknowledgement without writing a row."),
    ("notification-mattermost-inbound", "POST"): Exclusion(
        "webhook_ack_only", "Authenticates the Mattermost token and returns an acknowledgement without writing a row."),
    ("notification-discord-inbound", "POST"): Exclusion(
        "webhook_ack_only", "Authenticates Discord and returns a ping/interaction acknowledgement without writing a row."),
    ("wallet-apple-log", "POST"): Exclusion(
        "webhook_ack_only", "Acknowledges Apple diagnostics without storing the request or emitting a log."),
}

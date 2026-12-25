"""Every text column and display a /control/ page shows to a platform administrator without an access window.

`test_control_pages_mask_personal_data_b21.py` compares this list with the pages. A new readable column fails there until
it is masked (`PiiMaskingAdminMixin`) or listed: in SHOWN when it holds nothing about a person, else in
PERSONAL_WITH_REASON.
"""
from unittest import mock

from django.contrib import admin
from django.contrib.admin.utils import flatten_fieldsets
from django.db import models
from django.test import RequestFactory

from apps.accounts import admin_pii_masking as masking

TEXT = (models.CharField, models.TextField, models.JSONField, models.GenericIPAddressField)
GENERATED = (masking.LIST_PREFIX, masking.FORM_PREFIX, "secret__", "account__", "membership__")


def _text(model, names):
    found = set()
    for name in names:
        if not isinstance(name, str):
            found.add(f"{getattr(name, '__name__', 'display')}()")
        elif name.startswith("json__"):
            found.add(name.removeprefix("json__"))
        elif not name.startswith(GENERATED) and name not in ("__str__", "pk"):
            try:
                field = model._meta.get_field(name)
            except Exception:
                found.add(f"{name}()")
            else:
                if isinstance(field, TEXT) and not field.choices:
                    found.add(name)
    return found


def shown_text(monkeypatch):
    from apps.accounts.models import User
    admin.autodiscover()
    request = RequestFactory().get("/control/")
    request.user = User(pk=1, username="root", is_superuser=True, is_staff=True, is_active=True)
    monkeypatch.setattr(masking, "is_platform_superadmin", lambda user: True)
    monkeypatch.setattr(masking.PiiMaskingAdminMixin, "_masked_object", lambda self, request, obj: obj is not None)
    shown = {}
    for model, page in admin.site._registry.items():
        with mock.patch.object(type(page), "has_change_permission", lambda self, request, obj=None: False), \
                mock.patch.object(type(page), "has_view_permission", lambda self, request, obj=None: True):
            names = [*page.get_list_display(request), *flatten_fieldsets(page.get_fieldsets(request, model(pk=1)))]
        columns = _text(model, names)
        for inline in page.inlines:
            fields = inline.fields or [field.name for field in inline.model._meta.fields]
            columns |= {f"{inline.__name__}.{name}" for name in _text(inline.model, fields)}
        shown[model._meta.label] = columns
    return shown


def _table(lines):
    table = {}
    for line in lines.split("\n"):
        label, _, columns = line.strip().partition(": ")
        if label:
            table.setdefault(label, set()).update(columns.split())
    return table


def _with_reasons(groups):
    table = {}
    for lines in groups.values():
        for label, columns in _table(lines).items():
            table.setdefault(label, set()).update(columns)
    return table


PERSONAL_WITH_REASON = _with_reasons({
    "The applicant writes to the platform itself, not to a space (decision 114.4).": """
        hosting_requests.HostingRequest: applicant_email applicant_name applicant_phone inviter_summary()""",
    "The address or number of a business, a space or the platform, not of a person.": """
        integrations.PlatformEmailSettings: from_email
        integrations.PlatformWhatsAppSettings: phone_number_id
        organizations.Organization: billing_email contact_email
        apiclients.ApiClient: smtp_from_email()
        warranty.Warranty: vendor_contact""",
    "Sign-in protection: the operator reads the log to find an attack and to unlock an account.": """
        axes.AccessAttempt: get_data http_accept ip_address path_info post_data user_agent username
        axes.AccessFailureLog: http_accept ip_address path_info user_agent username
        axes.AccessLog: http_accept ip_address path_info user_agent username
        accounts.MemberClaimCode: consumed_ip""",
    "A user name or an outside account number tells accounts apart; the account page shows it too.": """
        accounts.User: username
        accounts.SocialIdentity: provider_sub
        accounts.PlatformPiiAccessGrant: subject_account()
        backup.RestoreOperation: requested_by_username_snapshot
        makerspaces.ImportedUserReconciliation: source_username""",
    "The person writes it for a profile page that others can read.": """
        makerspaces.AccountProfile: avatar_key bio domains education github_username headline institution interests languages links skills status_note
        makerspaces.MemberProfile: avatar_key bio domains education github_username headline institution interests languages links skills
        makerspaces.MemberProject: description image_key links subtitle tags title""",
    "A keyed one-way digest of an address; the address cannot be read from it.": """
        accounts.PasswordResetEnvelope: email_fingerprint
        accounts.StaffInvitation: email_hmac""",
    "Delivery counts and account numbers of an announcement, no address.": """
        space_controls.PlatformAnnouncement: email_deliveries""",
})

SHOWN = _table("""
    accounts.IPAccessRule: cidr note
    accounts.IPAutoBlock: is_active() network
    accounts.NativeAppRegistration: app_id min_supported_version signing_identities verifier_config_key
    accounts.OidcBrowserAttempt: provider
    accounts.OidcProvider: clear_client_secret() client_id client_secret_raw() display_name firebase_api_key
    accounts.OidcProvider: firebase_auth_domain hosted_project issuer jwks_url slug upstream_providers
    accounts.PasswordResetEnvelope: claim_owner
    accounts.PlatformAttestationSettings: app_display_name clear_play_integrity_credentials()
    accounts.PlatformAttestationSettings: play_integrity_service_account_raw()
    accounts.PlatformLoginMethods: sign_in_protection()
    accounts.PlatformPiiAccessGrant: reason
    accounts.PlatformSocialAuthSettings: apple_key_id apple_native_app_ids apple_private_key_raw() apple_service_id
    accounts.PlatformSocialAuthSettings: apple_team_id clear_github_client_secret() github_client_id
    accounts.PlatformSocialAuthSettings: github_client_secret_raw() google_android_client_id google_ios_client_id
    accounts.PlatformSocialAuthSettings: google_web_client_id
    accounts.SocialIdentity: provider
    accounts.StaffInvitation: granted_actions limits_snapshot machine_ids_snapshot machine_scope_snapshot
    accounts.StaffInvitation: role_snapshot state()
    accounts.User: SecurityAlertInline.delivery_state password restriction_reason
    analytics.AnalyticsConnection: dashboards grafana_dashboards grafana_url login_role metabase_url
    analytics.PlatformAnalyticsConnection: dashboards grafana_dashboards grafana_url login_role metabase_url
    apiclients.ApiClient: allowed_origins client_id edit_baseline() label last_seen_ip makerspace_public_api_key()
    apiclients.ApiClient: makerspace_public_code() smtp_host() smtp_password() smtp_port() smtp_use_ssl()
    apiclients.ApiClient: smtp_use_tls() smtp_username() telegram_bot_token() telegram_group_chat_id()
    apiclients.ApiClientImportApproval: approval_nonce approval_record_sha256 artifact_sha256 host_principal
    apiclients.ApiClientImportApproval: source_catalog_sha256 source_client_ref source_entry_sha256
    apiclients.ApiKeyRequest: allowed_origins label reason resolution_note
    audit.AuditBatch: signer_fingerprint
    audit.AuditLog: action meta target_id target_type
    audit.AuditSigningKey: activation_payload fingerprint
    audit.AuditSigningKeyRotation: new_fingerprint old_fingerprint payload
    audit.AuditVerificationRun: action_filter filter_fingerprint target_id_filter target_type_filter
    axes.AccessAttempt: status()
    backup.BackupArchive: archive_sha256 download_token_digest failure_detail format manifest object_key
    backup.BackupArchive: staging_object_key
    backup.BackupArtifactComponent: ciphertext_path ciphertext_sha256
    backup.BackupArtifactLedger: failure_code final_locator final_verified_sha256 format frozen_promotion_snapshot
    backup.BackupArtifactLedger: outer_manifest outer_manifest_sha256 outer_sha256 staging_locator
    backup.BackupArtifactLedger: staging_verified_sha256
    backup.BackupDestination: bucket endpoint_url last_error_code name new_access_key_id() new_secret_access_key()
    backup.BackupDestination: prefix region
    backup.BackupDestinationUpload: expected_sha256 format_snapshot last_error_code remote_locator scope_snapshot
    backup.BackupDestinationUpload: verified_sha256
    backup.BackupKeyFingerprint: fingerprint
    backup.BackupLease: name
    backup.BackupRun: failure_detail flag_snapshot
    backup.BackupRunCoverage: archive_sha256_snapshot
    backup.DeploymentDatabaseIdentity: artifact_sha256
    backup.DeploymentRecoveryState: acknowledgement quarantine_reason
    backup.PlatformBackupSettings: console() deployment() key_copy_confirmed_keys last_error
    backup.RestoreDrillReport: checks error_code error_detail
    backup.RestoreOperation: error_detail restore_diff
    backup.RestoreRollbackObject: copy_key module_key replacement_version_id source_absent_marker_version_id
    backup.RestoreRollbackObject: source_key source_version_id
    bookings.BookableSpace: clone_key_fingerprint clone_payload_fingerprint custom_form description image_key location
    bookings.BookableSpace: name pass_template
    bookings.Booking: custom_answers decision_reason pricing_snapshot status_before_cancel
    boxes.Box: code description kit_components label location qr_preview()
    boxes.BoxScan: box_qr() scanned_by()
    boxes.QrCode: external_value payload qr_preview()
    card_designs.StaffCard: membership_ref() number_text revoked_reason roles space() state()
    data_export.DataExportJob: download_token_digest failure_detail fidelity manifest object_key
    devices.Device: key_fingerprint name public_key
    devices.DeviceCommand: kind last_error_code
    devices.DeviceEnrollment: candidate_key_fingerprint
    devices.DeviceEvent: details device_id_snapshot device_name outcome
    devices.LabelPrintCommand: batch_title_snapshot result_code result_message
    devices.LabelPrintResult: response_command_status result_code
    devices.PrinterJob: external_job_id machine_name report_sha256 service_request_name telemetry_state
    events.Event: badge_template custom_form description location series_occurrence_key series_override_fields
    events.Event: status_label() tags timezone_name title venue_address venue_map_url
    events.EventOrder: currency event_ref() pricing_snapshot status_label()
    events.EventRegistration: event_ref() host_waiver_version_accepted quoted_currency space() status_before_cancel
    events.EventRegistration: status_label()
    events.EventSeries: custom_form description last_generation_error_code location recurrence_rule
    events.EventSeries: recurrence_timezone status_label() title venue_address venue_map_url
    evidence.EvidencePhoto: content_type object_key photo_preview() thumb()
    hardware_requests.HardwareRequest: rejection_reason requested_for review_link()
    hardware_requests.HardwareRequestItemAsset: asset_makerspace()
    hardware_requests.PublicProblemReport: note
    hardware_requests.PublicToolLoan: asset_ids qr_ids target_label target_type
    hardware_requests.RequesterAccountability: description
    hardware_requests.ReturnEvent: remark
    hosting_requests.HostingRequest: access_token_digest changes_note create_makerspace_link() description invite_note
    hosting_requests.HostingRequest: invite_token_digest link_delivery_status() location new_organization_name
    hosting_requests.HostingRequest: owner_choice_summary() proposed_slug rejection_reason space_name
    hosting_requests.HostingRequest: space_name_or_label() space_website_url
    integrations.ChatTemplate: event text_body
    integrations.EmailLog: audience connection_kind error event stream
    integrations.EmailNotificationMute: audience event stream target
    integrations.EmailSuppression: address_hash
    integrations.EmailTemplate: html_body key subject text_body
    integrations.MachineTypeEmailTemplate: html_body key subject text_body
    integrations.NotificationDeliveryLog: error event payload text_body
    integrations.NotificationDestination: credential_set() label new_webhook_url() signing_secret_set()
    integrations.NotificationDestination: telegram_chat_id
    integrations.NotificationRecipient: event
    integrations.PlatformEmailSettings: operational_notices provider_credentials() smtp_host smtp_username
    integrations.PlatformPushSettings: apns_key_id apns_private_key_raw() apns_team_id apns_topic
    integrations.PlatformPushSettings: clear_apns_credentials() clear_fcm_credentials() fcm_service_account_raw()
    integrations.PlatformSmsSettings: account_sid auth_token_raw() clear_auth_token() from_number
    integrations.PlatformSmsSettings: notifications_from_number
    integrations.PlatformWhatsAppSettings: access_token_raw() app_id app_secret_raw() business_account_id
    integrations.PlatformWhatsAppSettings: callback_url() clear_access_token() clear_app_secret()
    integrations.PlatformWhatsAppSettings: webhook_verify_token
    integrations.WhatsAppTemplateBinding: components() event feature language parameters template_name
    inventory.Category: icon name slug
    inventory.InventoryAsset: asset_tag notes qr_preview() serial_number
    inventory.InventoryProduct: barcode borrowing_terms clear_image() cost_currency cost_unit description image_key
    inventory.InventoryProduct: image_preview() image_upload() kit_components manufacturer model name sku
    inventory.InventoryProduct: storage_location supplier
    machines.CertificationGrant: notes
    machines.CertificationType: description
    machines.GuestCertificationGrant: notes
    machines.Machine: camera_feed_url firmware_version image_key location name notes public_fields service_file_policy
    machines.Machine: type_payload
    machines.MachineAccessGrant: note
    machines.MachineConsumable: label note
    machines.MachineConsumableAdjustment: reason
    machines.MachineConsumablePool: brand color color_hex cost_currency cost_unit label() lot_code material
    machines.MachineDocument: content_type object_key original_filename
    machines.MachineErrorLog: message
    machines.MachineServiceRequest: capability_payload changes_code changes_message description fail_code fail_fault
    machines.MachineServiceRequest: failure_outcome material_note member_note payment_status pickup_code
    machines.MachineServiceRequest: pickup_location quote_digest quote_snapshot reason reject_code
    machines.MachineServiceRequest: run_consumable_color run_consumable_label run_consumable_material
    machines.MachineServiceRequest: run_machine_model run_machine_name source_link title urgent_reason
    machines.MachineType: capability_config icon intake_schema managing_action name slug
    machines.MachineUsageEntry: outcome reason title
    machines.MembershipMachineScope: membership_ref() space()
    machines.MembershipMachineTypeScope: membership_ref() space()
    machines.PrintingCutoverRepair: detail legacy_model
    machines.ServiceBucket: description name
    machines.ServiceQueue: description name
    machines.ServiceRequestConsumption: label
    machines.ServiceRequestFile: content_type file_policy_name object_key original_filename
    maintenance.MaintenanceLog: cost_currency parts_note summary
    maintenance.MaintenanceLogDocument: content_type machine() object_key original_filename
    maintenance.MaintenanceSchedule: description
    makerspaces.ImportedUserReconciliation: source_user_id
    makerspaces.Makerspace: archive_request_status() backup_summary() capabilities() capability_purge_link()
    makerspaces.Makerspace: clear_cover() clear_logo() confirm_staff_limits() console_links() cover_preview()
    makerspaces.Makerspace: cover_upload() create_staff_account_link() encryption_keys_summary() frontend_domain
    makerspaces.Makerspace: frontend_mode() location logo_preview() logo_upload() messaging_status() name public_code
    makerspaces.Makerspace: security_settings_summary() slug
    makerspaces.MakerspaceArchiveRequest: reason resolution_note
    makerspaces.MakerspaceMembership: additional_role_names() waiver_version_accepted witnessed_waiver_version
    makerspaces.MakerspaceRole: action_count() granted_actions name slug
    makerspaces.MakerspaceWaiver: body version
    makerspaces.MemberCard: number_text photo_consent_locale photo_consent_version photo_content_type photo_object_key
    makerspaces.MemberCard: revoked_reason verify_consent_version
    makerspaces.MembershipAdditionalRole: membership_ref() space()
    makerspaces.MembershipPlan: application_schema currency description name payment_instructions reminder_days_after
    makerspaces.MembershipPlan: reminder_days_before renew_into sac_code slug
    makerspaces.MembershipRequest: application_schema changes_note charge_currency decision_note held_from_state
    makerspaces.MembershipRequest: hold_note vouch_code
    makerspaces.PendingImportedMembership: archived_role_label source_membership_id unresolved_reason
    makerspaces.PendingImportedMembership: waiver_version_accepted witnessed_waiver_version
    makerspaces.SpacePackProfile: name pack
    makerspaces.SubdomainRequest: note requested_label
    managed_hosting.HostingInvoice: billing_contact_ids currency description makerspace_name number provider
    managed_hosting.HostingInvoice: provider_session_id unclosed_pages void_reason
    managed_hosting.HostingPlan: allowed_modules currency description key limits name
    managed_hosting.PlatformHostingBillingSettings: notice_templates
    managed_hosting.PlatformLimitDefault: key
    managed_hosting.PlatformThrottleRate: rate scope
    managed_hosting.SpaceHostingType: type_label()
    managed_hosting.SpacePlanAssignment: reminders_sent
    notifications.Notification: body event title url_path
    oauth2_provider.AccessToken: masked_token() resource scope token_checksum
    oauth2_provider.Application: allowed_origins client_id client_secret name post_logout_redirect_uris redirect_uris
    oauth2_provider.Grant: claims code_challenge masked_code() nonce redirect_uri resource scope
    oauth2_provider.IDToken: scope
    oauth2_provider.RefreshToken: masked_token() resource token_checksum
    operations.InventoryAdjustment: reason
    operations.PeriodicTaskRun: last_error name status()
    operations.QrPrintBatch: QrPrintBatchItemInline.label_text QrPrintBatchItemInline.target_type title
    operations.ReportSchedule: ReportDeliveryInline.error ReportDeliveryInline.object_key condition filters grain
    operations.ReportSchedule: recipient_actions recipient_roles report_key
    operations.StockTransfer: StockTransferLineInline.from_status StockTransferLineInline.notes
    operations.StockTransfer: StockTransferLineInline.to_status reason
    operations.StocktakeSession: StocktakeLineInline.notes notes
    organizations.Organization: description edit_version() legal_name logo_key name registration_number slug website
    organizations.OrganizationMembership: edit_version() governance_actions granted_actions
    payments.Donation: currency status_label()
    payments.DonationCampaign: currency description name slug
    payments.LedgerEntry: category currency description machine_type_label reference source_id source_kind void_reason
    payments.MakerspacePaymentSettings: configured() confirm_reprice() default_currency stripe_publishable_key
    payments.MakerspacePaymentSettings: stripe_secret_key stripe_webhook_secret
    payments.ManualSettlement: currency payment_ref() reference space()
    payments.Payment: currency external_order_id external_payment_id method_label pricing_snapshot rendered_subject()
    payments.Payment: status_label() stripe_checkout_session_id stripe_connected_account_id stripe_payment_intent_id
    payments.Payment: subject_label tax_snapshot
    payments.PaymentDispute: currency payment_ref() provider provider_dispute_id provider_status reason status_label()
    payments.PlatformStripeConnectSettings: stripe_connect_client_id stripe_publishable_key stripe_secret_key
    payments.PlatformStripeConnectSettings: stripe_webhook_secret
    payments.Refund: capture_payment_key currency external_refund_id payment_ref() reason reference space()
    payments.Refund: status_label()
    payments.RefundCase: payment_ref() policy_snapshot space() status_label()
    procurement.ToBuyItem: link name vendor_name
    procurement.ToBuyReceipt: object_key
    shop.ShopOrder: close_reason currency pricing_snapshot request_fingerprint status_label()
    shop.ShopOrderReturn: order_ref()
    shop.ShopProduct: category description hsn_code image_key name slug unit
    shop.ShopSettings: pickup_note policy_text
    shop.ShopStockMovement: reason
    space_controls.PlatformAnnouncement: body submission_key submission_payload title
    space_controls.SpaceControlState: read_only_reason reminders_sent schedule_note suspension_reason
    tenant_migration.DisclosureClosureApproval: approved_identity_ids closure_digest identity_ids
    tenant_migration.SelfHostMoveRequest: artifact_path artifact_sha256 decision_note failure_code move_page() note
    tenant_migration.SelfHostMoveRequest: recipient_fingerprint
    tenant_migration.TenantDumpCapture: artifact_sha256 catalog_digest content_ledger database_image_sha256
    tenant_migration.TenantDumpCapture: derivation_policy_sha256 download_token_digest manifest
    tenant_migration.TenantDumpCapture: money_fingerprint_sha256 object_key object_ledger object_ledger_sha256
    tenant_migration.TenantDumpCapture: parent_database_sha256 parent_object_ledger_sha256 refusal_code refusal_detail
    tenant_migration.TenantDumpCapture: source_deployment_identity source_makerspace_slug tenant_recipients
    tenant_migration.TenantDumpCapture: unpublished_object_key
    tenant_migration.TenantMigrationExportJob: archive_digest closure_digest target_age_recipient
    warranty.Warranty: host() vendor_name
    warranty.WarrantyDocument: content_type object_key original_filename
""")

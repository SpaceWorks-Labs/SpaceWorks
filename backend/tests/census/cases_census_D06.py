"""Behavioral adapters are deliberately explicit; discovery never grants coverage."""
from tests.census.outbound_inventory_census_D06 import inventory
from tests.census.storage_cases_census_D06 import STORAGE_CASES
from tests.census.completion_bindings_D06 import COMPLETION_BINDINGS

# (path, lexical function, final callee name) -> proving test family.
RUNNERS = {
    ("apps/integrations/telegram.py", "send_message", "urlopen"): "legacy_telegram",
    ("apps/integrations/webhooks.py", "_post_to_target", "request"): "room_webhook",
    ("apps/integrations/sms/twilio.py", "TwilioSmsProvider.send", "urlopen"): "otp_sms",
    ("apps/integrations/notification_telegram_transport.py", "call", "urlopen"): "telegram",
    ("apps/integrations/notification_slack_http.py", "api", "request"): "chat_api",
    ("apps/integrations/notification_wa_twilio_http.py", "_call", "open"): "wa_twilio",
    ("apps/integrations/notification_wa_meta_http.py", "graph", "request"): "wa_meta",
    ("apps/integrations/messaging/transport.py", "send_request", "open"): "messaging",
    ("apps/payments/providers/razorpay.py", "RazorpayProvider._request", "urlopen"): "razorpay",
    ("apps/accounts/oidc_browser_http.py", "_json_request", "method"): "oidc",
    ("apps/accounts/oidc_pinned_http.py", "pinned_request", "request"): "oidc_pinned",  # decision 1054 Clerk pin; the plain call stays above
    ("apps/accounts/github_http.py", "_json_request", "method"): "github_oauth",
    ("apps/accounts/social_jwt.py", "_fetch_jwks", "get"): "social_jwks",
    ("apps/makerspaces/profile_github_fetch.py", "fetch_calendar", "urlopen"): "github_profile",
    ("apps/makerspaces/profile_github_fetch.py", "fetch_database_id", "urlopen"): "github_profile",
    ("apps/makerspaces/github_contributions.py", "fetch_total", "urlopen"): "github_profile",
    ("apps/evidence/storage.py", "_object_head", "head_object"): "evidence",  # the validator reads the head here
    ("apps/evidence/storage.py", "validate_evidence_object", "get_object"): "evidence",
    ("apps/payments/stripe_client.py", "create_checkout_session", "create"): "stripe_checkout",  # and its retry
    ("apps/object_storage.py", "bucket_answers", "list_objects_v2"): "new_bucket_answer",
    ("apps/payments/stripe_client.py", "create_refund", "create"): "stripe_refund",
    ("apps/payments/stripe_client.py", "cancel_payment_intent", "cancel"): "stripe_close",
    ("apps/payments/stripe_client.py", "expire_checkout_session", "expire"): "stripe_close",
    ("apps/payments/stripe_client.py", "checkout_session_is_closed", "retrieve"): "stripe_close",
    ("apps/payments_rail/provider_poll.py", "_stripe_checkout", "retrieve"): "stripe_poll",
    ("apps/payments_rail/provider_poll.py", "_find_stripe_refund", "list"): "stripe_poll",
    ("apps/payments_rail/provider_poll.py", "poll_refund", "retrieve"): "stripe_poll",
    ("apps/payments/stripe_client.py", "create_payment_intent", "create"): "stripe_native",
    ("apps/payments/stripe_client.py", "retrieve_payment_intent", "retrieve"): "stripe_native",
    ("apps/integrations/mail_providers/delivery.py", "send", "send"): "smtp_worker",
    ("apps/integrations/mail_providers/probe_space.py", "probe_space_smtp", "send"): "smtp_probe",
    ("apps/integrations/mail_providers/sendgrid.py", "EmailBackend.send_messages", "post"): "sendgrid",
    ("apps/encryption/account_readiness.py", "AccountKmsBroker.wrap_dek", "encrypt"): "kms",
    ("apps/encryption/account_readiness.py", "AccountKmsBroker.unwrap_dek", "decrypt"): "kms",
    ("apps/encryption/brokers/aws_kms.py", "AwsKmsBroker.create_dek", "generate_data_key"): "kms",
    ("apps/encryption/brokers/aws_kms.py", "AwsKmsBroker.wrap_dek", "encrypt"): "kms",
    ("apps/encryption/brokers/aws_kms.py", "AwsKmsBroker.unwrap_dek", "decrypt"): "kms",
}

PROOFS = {
    "legacy_telegram": "test_channels_census_D06.py::test_legacy_telegram_refuses_failed_acceptance",
    "room_webhook": "test_channels_census_D06.py::test_room_webhook_failure_is_typed_and_logged",
    "otp_sms": "test_channels_census_D06.py::test_otp_sms_refuses_failed_acceptance",
    "telegram": "test_personal_channels_census_D06.py::test_telegram_transport_failure",
    "chat_api": "test_personal_channels_census_D06.py::test_shared_chat_transport_failure",
    "wa_twilio": "test_personal_channels_census_D06.py::test_whatsapp_twilio_failure",
    "wa_meta": "test_personal_channels_census_D06.py::test_whatsapp_meta_failure",
    "messaging": "test_personal_channels_census_D06.py::test_messaging_transport_failure",
    "razorpay": "test_payments_storage_census_D06.py::test_razorpay_fault_is_typed_and_logged",
    "evidence": "test_payments_storage_census_D06.py::test_evidence_fault_maps_to_exact_503",
    "oidc": "test_identity_census_D06.py::test_oidc_transport_failure",
    "oidc_pinned": "test_identity_census_D06.py::test_oidc_pinned_transport_failure",
    "github_oauth": "test_identity_census_D06.py::test_github_oauth_transport_failure",
    "social_jwks": "test_identity_census_D06.py::test_social_jwks_failure",
    "github_profile": "test_identity_census_D06.py::test_github_profile_failure",
    "storage_client": "test_storage_clients_census_D06.py::test_storage_client_refuses_failure",
    "stripe_checkout": "test_stripe_census_D06.py::test_stripe_checkout_failure",
    "stripe_refund": "test_stripe_census_D06.py::test_stripe_refund_failure",
    "stripe_close": "test_stripe_census_D06.py::test_stripe_close_requires_authoritative_acceptance",
    "stripe_poll": "test_stripe_census_D06.py::test_stripe_poll_preserves_unknown_outcome",
    "stripe_native": "test_stripe_flow_census_D06.py::test_native_intent_failure_is_503_and_rolls_back",
    "smtp_worker": "test_mail_census_D06.py::test_smtp_worker_preserves_domain_and_failure_intent",
    "smtp_probe": "test_mail_census_D06.py::test_smtp_probe_does_not_verify_failed_account",
    "sendgrid": "test_mail_census_D06.py::test_sendgrid_failure_crosses_real_worker",
    "kms": "test_kms_census_D06.py::test_broker_failure_never_returns_key_material",
    "event_storage_completion": "test_completion_event_storage_D06.py::test_event_storage_failure_refuses_exact_site",
    "requests_completion": "test_completion_requests_D06.py::test_requests_completion_refuses_selected_call",
    "httpx_completion": "test_completion_httpx_D06.py::test_httpx_completion_keeps_failure_boundary",
    "pinned_completion": "test_completion_pinned_D06.py::test_pinned_failure_reaches_real_exchange",
    "urllib_completion": "test_completion_urllib_D06.py::test_urllib_completion_refuses_transport_failure",
    "artifact_storage_completion": "test_completion_artifact_storage_D06.py::test_artifact_storage_refuses_selected_site",
    "qualification_completion": "test_completion_probe_flow_D06.py::test_qualification_failure_invalidates_only_selected_proof",
    "platform_stripe_completion": "test_completion_platform_stripe_D06.py::test_platform_stripe_refuses_failed_exchange",
    "redis_live_completion": "test_completion_redis_D06.py::test_live_redis_failure_preserves_committed_category_and_audit",
    "backup_io_completion": "test_completion_backup_io_D06.py::test_backup_io_failure_reaches_exact_call_and_preserves_ownership",
    "capability_io_completion": "test_completion_capability_io_D06.py::test_capability_io_refuses_selected_site",
    "domain_storage_completion": "test_completion_domain_storage_D06.py::test_domain_storage_failure_has_no_false_attachment",
    "audit_storage_completion": "test_completion_audit_storage_D06.py::test_audit_object_sink_refuses_selected_site",
    "maintenance_storage_completion": "test_completion_maintenance_storage_D06.py::test_maintenance_failure_keeps_recovery_material",
    "certificate_storage_completion": "test_completion_certificate_storage_D06.py::test_certificate_render_failure_keeps_owner_and_immutable_pdf",
    "bucket_migration_completion": "test_completion_bucket_migration_D06.py::test_empty_bucket_failure_never_rebinds_or_releases_pause",
}

# Calls added up to 1 January 2027: one failure test each, database-free; it is also the caller-state proof.
NEW_SITE_PROOFS = {
    "new_email_change_mail": ("test_outbound_new_sites_D06.py::"
        "test_an_email_change_mail_nobody_accepted_is_a_typed_refusal"),
    "new_photo_sweep": ("test_outbound_new_sites_D06.py::"
        "test_a_staged_photo_sweep_that_cannot_list_deletes_nothing"),
    "new_claimed_copy": ("test_outbound_new_sites_D06.py::"
        "test_a_copy_that_times_out_is_still_remembered_and_removed"),
    "new_claimed_removal": ("test_outbound_new_sites_D06.py::"
        "test_a_removal_that_times_out_keeps_the_reservation_for_the_sweep"),
    "new_purge_version_check": ("test_outbound_new_sites_D06.py::"
        "test_a_version_check_that_times_out_is_not_read_as_gone"),
    "new_operator_alert": ("test_outbound_new_sites_D06.py::"
        "test_an_operator_alert_nobody_accepted_gives_the_day_back"),
    "new_hosting_refund_send": ("test_outbound_new_sites_D06.py::"
        "test_an_unanswered_refund_stays_sent_and_is_not_read_as_refused"),
    "new_hosting_refund_read": ("test_outbound_new_sites_D06.py::"
        "test_a_refund_lookup_that_times_out_writes_no_answer"),
    "new_hosting_refund_razorpay": ("test_outbound_new_sites_D06.py::"
        "test_an_empty_refund_list_means_unknown_unless_the_provider_refused"),
    "new_hosting_delayed_debit": ("test_outbound_new_sites_D06.py::"
        "test_a_delayed_debit_that_cannot_be_read_blocks_a_second_page"),
    "new_upload_parts": ("test_outbound_new_sites_D06.py::"
        "test_an_upload_whose_parts_cannot_be_listed_is_not_completed"),
    "new_usage_parts": ("test_outbound_new_sites_D06.py::"
        "test_parts_that_cannot_be_listed_are_recorded_as_unknown_usage"),
    "new_bucket_answer": ("test_outbound_new_sites_D06.py::"
        "test_a_bucket_that_does_not_answer_never_turns_into_a_lost_file"),
}
PROOFS.update(NEW_SITE_PROOFS)


# Status is scoped: sibling event/notification pins and older malformed-metadata
# parameters stay pinned. Fix 1 / Fix 2 record the observed runtime failures;
# authored defects-H/J fixes require the orchestrator's regression runs.
DEFECT_FIXES = {
    ("CENSUS-D06-14", "owner availability diagnostic"): "fixed in defects-J",
    ("CENSUS-D06-22", "adapter retry diagnostic"): "fixed in defects-J",
    ("CENSUS-D06-35", "model-specific bucket retention preflight"): "fixed in defects-J",
    ("CENSUS-D06-13", "storage HTTP probes"): "fixed in defects-H",
    ("CENSUS-D06-16", "font catalogue diagnostic"): "fixed in defects-H",
    ("CENSUS-D06-17", "apps/card_designs/images.py"): "fixed in defects-H",
    ("CENSUS-D06-17", "apps/makerspaces/website_assets.py"): "fixed in defects-H",
    ("CENSUS-D06-17", "apps/makerspaces/website_serving.py"): "fixed in defects-H",
    ("CENSUS-D06-17", "apps/private_uploads.py"): "fixed in defects-H",
    ("CENSUS-D06-18", "saved resume diagnostic"): "fixed in defects-H",
    ("CENSUS-D06-19", "qualification diagnostic"): "fixed in defects-H",
    ("CENSUS-D06-20", "machine document diagnostic"): "fixed in defects-H",
    ("CENSUS-D06-21", "JWKS refusal audit and diagnostic"): "fixed in defects-H",
    ("CENSUS-D06-24", "malformed hosting checkout"): "fixed in defects-H",
    ("CENSUS-D06-25", "backup and offsite parser boundaries"): "fixed in defects-H",
    ("CENSUS-D06-26", "capability callers and sampler"): "fixed in defects-H",
    ("CENSUS-D06-27", "storage sampler diagnostic"): "fixed in defects-H",
    ("CENSUS-D06-28", "non-event domain storage callers"): "fixed in defects-H",
    ("CENSUS-D06-29", "machine job reader HEAD"): "fixed in defects-H",
    ("CENSUS-D06-30", "booking cleanup diagnostic"): "fixed in defects-H",
    ("CENSUS-D06-31", "audit object parser boundaries"): "fixed in defects-H",
    ("CENSUS-D06-32", "settled rollback cleanup diagnostic"): "fixed in defects-H",
    # The same D06-28 copy fix also resolves this older confirmed parameter.
    ("CENSUS-D06-6", "apps/inventory/public_image_storage.py:copy_object"): "fixed in defects-H",
}


def runner_for(site):
    if site.key in COMPLETION_BINDINGS:
        return COMPLETION_BINDINGS[site.key]
    if (site.path, site.owner) in STORAGE_CASES:
        return "storage_client"
    return RUNNERS.get((site.path, site.owner, site.callee.rsplit(".", 1)[-1]))


def sites_for(family):
    return tuple(site for site in inventory() if runner_for(site) == family)


def site_id(site):
    return site.key

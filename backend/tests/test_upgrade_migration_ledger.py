"""Every migration since 0.9.3 that could refuse old data is handled before or in the update, or known safe.

A new one fails here. Look at what it does to rows that 0.9.3 could hold. If it can refuse them, add a check to
``upgrade_preflight`` (or settle the rows in the migration and say so there) and list it under ``HANDLED``; otherwise list it under the reason it cannot.
"""
from apps.makerspaces.migration_support import upgrade_preflight
from tests.upgrade_migration_scan import can_refuse, flagged_migrations

HANDLED = {
    "accounts.0042_deployment_app_identity": "duplicate_app_problems",
    "backup.0034_main_component_only": "old_archive_notice",
    "events.0043_events_programme_backfills": "duplicate_place_notice",
    "makerspaces.0092_fixed_roles_data": "role_rule_problems",
}
SAFE = {
    "the rule is about new columns or tables, which start empty or with a value that passes": """
        accounts.0032_account_context accounts.0041_reconcile_native_account_context
        accounts.0049_unified_accounts_schema accounts.0054_staff_grant_any_primary_method
        accounts.0055_device_event_grant accounts.0062_device_grant_passkey_login
        accounts.0070_staff_invitation_email_hmac bookings.0028_booking_is_house bookings.0033_space_clone_replay
        boxes.0013_qrcode_external_source events.0048_gf4_contributor_policy events.0050_gf4_event_accent
        events.0061_l1_public_surface events.0062_l2_communications events.0064_l6_ticketing
        events.0094_series_invites_checkin_lists hardware_requests.0033_submission_idempotency
        integrations.0034_messaging_m1h integrations.0060_canonical_email_identity
        inventory.0017_l12_consumables_expected_back machines.0045_job_submission_idempotency
        machines.0046_machine_usage_price makerspaces.0115_financial_year_start_month
        makerspaces.0116_membership_lifecycle makerspaces.0145_member_card_number_text_verify_name
        makerspaces.0159_plan_payment_mode_renewal_conditions operations.0020_stock_transfer_idempotency
        payments.0022_bd_r1_bills_branding payments.0031_l5_finance_ledger_tax payments.0050_fy_receipts_series
        payments.0053_capture_refund_balances payments.0056_refund_request_key
        payments.0057_programme_charge_generation payments.0061_booking_charge_generation
        payments.0062_submission_fee_generation presence.0003_presence_programme
    """,
    "0.9.3 already enforces the same or a stricter rule, or the rule only widens": """
        accounts.0035_as_p2_password_reset accounts.0050_unified_accounts_convert
        accounts.0077_walk_in_address_is_a_contact events.0102_active_registration_email
        evidence.0010_unusable_evidence_state makerspaces.0114_membership_track
        makerspaces.0149_request_changes_join_fields makerspaces.0161_join_order_request_first
        payments.0052_dues_per_activation tenant_migration.0016_reopened_handoff_history
    """,
    "the same migration, or an earlier one, puts the rows into the required shape first": """
        bookings.0014_booking_arrival bookings.0035_rollback_defaults makerspaces.0093_fixed_roles_constraint
        makerspaces.0099_shared_page_handles makerspaces.0121_technician_role_schema
        makerspaces.0125_shop_manager_role_schema makerspaces.0141_fundraising_role_schema
        presence.0009_rollback_defaults
    """,
    "only adds rows, after events.0043 has settled the places; it refuses nothing": """
        payments.0067_duplicate_place_refund_cases
    """,
    "widens money columns, which every old value fits": """
        bookings.0030_money_three_decimals events.0092_money_three_decimals inventory.0022_money_three_decimals
        machines.0037_money_three_decimals maintenance.0012_money_three_decimals
        makerspaces.0143_money_three_decimals payments.0049_money_three_decimals
        procurement.0011_money_three_decimals
    """,
    "stops only on the way back, on a wrong database program or function, or on rows 0.9.3 cannot have": """
        backup.0028_extension_digest_namespace events.0046_g2c_private_assets
        events.0047_gf4_registration_documents events.0056_stage_runtime evidence.0008_receipt_storage_identity
        integrations.0042_notification_history_conversion integrations.0044_restore_receipt_received_at
        makerspaces.0108_membership_requires_member_accounts makerspaces.0111_fold_modules_and_settings_grants
        makerspaces.0119_retire_staff_mfa_feature makerspaces.0154_retire_printing_module
        makerspaces.0156_fundraising_role_550 makerspaces.0170_encrypt_legacy_integration_secrets
        makerspaces.0180_guest_erasure_requests notifications.0009_envelope_push_conversion
        operations.0016_cloud_accounting procurement.0012_cost_currencies shop.0004_money_three_decimals
        tenant_migration.0020_aborted_import_people
    """,
}


def test_every_migration_that_could_refuse_old_data_is_accounted_for():
    safe = [name for names in SAFE.values() for name in names.split()]
    assert len(safe) == len(set(safe)) and not set(safe) & set(HANDLED)
    flagged = set(flagged_migrations())
    assert flagged - set(safe) - set(HANDLED) == set()
    assert set(HANDLED) <= flagged
    for check in HANDLED.values():
        assert callable(getattr(upgrade_preflight, check)), check


def test_a_new_rule_on_an_old_table_and_a_new_refusal_are_found():
    rule = 'migrations.AddConstraint("presencesession", models.CheckConstraint(name="x", condition=models.Q()))'
    assert can_refuse(rule, {"presencesession"}) and not can_refuse(rule, set())
    assert can_refuse('def forwards(apps, editor):\n    raise RuntimeError("no")\n', set())
    assert can_refuse('migrations.AlterField("user", "email", models.EmailField(unique=True))', {"user"})
    assert not can_refuse('migrations.AddField("user", "note", models.TextField(default=""))', {"user"})

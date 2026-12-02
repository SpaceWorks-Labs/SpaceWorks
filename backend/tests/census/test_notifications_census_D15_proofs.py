"""Retain behavioral evidence by exact path::name, without importing its fixtures.

These citations describe their actual scope. The source inventory is not evidence
of recipient, permission, transport, transaction or every-entrypoint behavior.
"""
import ast

import pytest

from tests.census.cited_proofs_cx9_recon import assert_cited, source_of

pytestmark = pytest.mark.area_notifications

PROOFS = (
    ("transaction.commit", "tests/notifications_contract/test_outbox_models.py::test_intent_written_before_commit_enqueue_after_commit",
     ("assert calls == []", "assert calls == [row.pk]")),
    ("transaction.rollback", "tests/notifications_contract/test_outbox_models.py::test_rollback_removes_intent_and_enqueue",
     ("not NotificationEnvelope.objects.exists()", "not calls")),
    ("source.retry", "tests/notifications_contract/test_delivery.py::test_withdrawn_source_and_consent_block_queued_send",
     ('row.state == "skipped"', "not c.fake.calls")),
    ("endpoint.generation", "tests/notifications_contract/test_delivery.py::test_callback_cannot_cross_provider_generation",
     ("assert not apply_callback", 'row.state == "accepted"')),
    ("endpoint.revoked", "tests/notifications_contract/test_delivery.py::test_revoked_preference_during_retry_blocks_transport",
     ('row.state == "skipped"', "len(c.fake.calls) == 1")),
    ("loan.web_native", "tests/hardware_requests/test_issue_return_notification_surface_parity.py::test_issue_return_and_replay_have_one_confirmation_per_outcome",
     ('[False, True]', '"direct", "public"', 'response.data["code"] == "invalid_transition"', 'intents.count() == before')),
    ("loan.kiosk_device", "tests/hardware_requests/test_issue_return_notification_surface_parity.py::test_reviewed_kiosk_replay_uses_real_notifiers_once",
     ("assert", "replay")),
    ("loan.contact", "tests/hardware_requests/test_issue_return_notification_surface_parity.py::test_real_confirmed_contact_gets_same_loan_mail_and_no_principal_envelope",
     ("assert", "recipient")),
    ("loan.concurrency", "tests/hardware_requests/test_issue_return_notification_surface_parity.py::test_competing_direct_returns_commit_one_confirmation",
     ("assert", "NotificationEnvelope")),
    ("programme.independent_mail", "tests/events/test_programme_notification_census.py::test_stage_activation_produces_owner_mail_without_inbox_and_honours_event_optout",
     ("assert", "resolve")),
    ("programme.gallery", "tests/events/test_programme_notification_census.py::test_gallery_publication_and_real_consent_withdrawal_are_owner_inbox_only",
     ("assert", "gallery_withdrawn")),
    ("quota.recipients", "tests/managed_hosting/test_limit_notice_routing.py::test_threshold_and_refusal_share_one_full_notice_with_exact_current_recipients",
     ("rows.count() == 4", "rows.count() == 6", "foreign")),
    ("quota.independent_mail", "tests/managed_hosting/test_limit_notice_routing.py::test_summary_narrowing_never_silences_independent_quota_mail",
     ('"quota_warning"', "prepare(log) is True", "recipient_id")),
    ("governance.controls", "tests/managed_hosting/test_limit_notice_routing.py::test_platform_control_transition_uses_custom_mail_to_its_exact_managers",
     ('"private suspension explanation" not in', '"platform"', "count() == 1")),
    ("policy.delegation_lock", "tests/notifications/test_security_money_template_editors.py::test_reimbursement_editor_requires_delegation_and_obeys_space_manager_lock",
     ('(403, "setting_not_delegated")', '(403, "setting_locked")')),
    ("policy.quiet_dst", "tests/notifications/test_notification_census_drift.py::test_personal_quiet_end_handles_gap_fold_midnight_and_equal_boundaries",
     ("America/New_York", 'until(envelope, "in_app", now) is None')),
    ("policy.mandatory", "tests/notifications/test_notification_census_drift.py::test_required_mail_is_locked_in_readback_and_optional_choices_stay_narrow",
     ("response.status_code == 400", '.code == "invalid"')),
    ("operations.cooldown", "tests/notifications/test_terminal_failure_escalation.py::test_first_failure_six_hour_cooldown_and_scheduled_escalation",
     ("assert", "timedelta(hours=6)")),
    ("operations.recovery", "tests/notifications/test_terminal_failure_escalation.py::test_recovery_invalidates_old_notice_and_terminal_history_does_not_reopen",
     ("prepare(alert) is False", 'action="operations.failure_opened").count() == 1')),
    ("governance.state_refusal", "tests/organizations/test_review_census_cx9_wp4r3b.py::test_every_review_state_decision_pair_changes_once_or_refuses_without_writes",
     ('(409, "organization_conflict")', "snapshot() == before", "snapshot() == after")),
    ("hosting.authority", "tests/managed_hosting/test_billing_notifications.py::test_own_space_has_no_reminders_and_revoked_manager_cannot_read_notice",
     ("assert", "False")),
    ("governance.review_retry", "tests/notifications/test_governance_notice_policy.py::test_organization_review_receipt_has_exact_recipients_and_cannot_replay_old_review",
     ("prepare(log) is False", "prepare(decision) is False", "count() == 1")),
    ("governance.control_retry", "tests/notifications/test_governance_notice_policy.py::test_control_retries_rebuild_private_content_and_recheck_current_authority",
     ("prepare(log) is False", '"private internal suspension reason" not in')),
)


@pytest.mark.parametrize("scope,citation,oracles", PROOFS, ids=[row[0] for row in PROOFS])
def test_cited_proof_exists_and_keeps_its_assertions(scope, citation, oracles):
    assert_cited(citation, *oracles)
    tree = ast.parse(source_of(citation))
    assert any(isinstance(node, ast.Assert) for node in ast.walk(tree)), scope


def test_proof_scopes_and_citations_are_unique():
    assert len(PROOFS) == len({scope for scope, _, _ in PROOFS})
    assert len(PROOFS) == len({citation for _, citation, _ in PROOFS})

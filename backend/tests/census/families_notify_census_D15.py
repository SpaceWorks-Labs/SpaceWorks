"""DECLARED notify families: producers the call graph cannot see (signals, ports, dynamic events).

Each row is (id, regex over ``path::qualname``, reason, event keys, (citation, oracle strings...)). The citation is a
behavioural test that is re-read by ``assert_cited``; a deleted or weakened proof turns the census red.
"""
LOAN_KIOSK = "tests/hardware_requests/test_issue_return_notification_surface_parity.py::test_reviewed_kiosk_replay_uses_real_notifiers_once"
ACCESS = "tests/accounts/test_authority_change_notifications.py::test_access_status_confirmation_once_and_rollback"
MFA = "tests/accounts/test_security_alerts.py::test_mfa_change_and_lockout_alerts"
ORG = "tests/organizations/test_authority_notice_completion.py::test_invitation_acceptance_departure_and_organization_delete_use_the_model_seam"
HOSTING = "tests/hosting_requests/test_notifications.py::test_each_event_goes_to_the_right_recipient_as_platform_mail"

PASSKEY = "tests/accounts/test_passkey_new_device_notifications.py::test_browser_and_native_passkey_new_device_alert_once"
CONTROL_PASSWORD = "tests/accounts/test_control_password_change_aud_security.py::test_the_change_revokes_audits_alerts_and_keeps_this_session"
CONTROL_PASSWORD_SET = "tests/accounts/test_sign_in_doors_aud_security.py::test_a_password_set_by_the_superadmin_revokes_audits_and_alerts"
PASSWORD = "tests/accounts/test_security_alerts.py::test_password_change_alerts_and_keeps_the_changing_device"
SUBMIT = "tests/test_notification_fanout.py::test_hardware_submitted_adapter_calls_one_fanout_and_carries_no_buttons"
CONTROLS = "tests/managed_hosting/test_limit_notice_routing.py::test_platform_control_transition_uses_custom_mail_to_its_exact_managers"
REVIEW = "tests/notifications/test_governance_notice_policy.py::test_organization_review_receipt_has_exact_recipients_and_cannot_replay_old_review"

SESSION_CHARGE = "tests/machines/test_notice_proofs_d15_money.py::test_machine_session_charge_raised_notifies_the_member_once_and_a_refused_confirm_adds_none"
# PAYOUT_HOLD (tests/payments/test_notice_proofs_d15_payout_eligibility.py) is no longer cited here: since the member event "held"
# joined the catalogue (INTEGRATE-2) the payout hold writers classify as DIRECT notify writers, which precedes declared rows.
ANNOUNCE = "tests/r2_superadmin_local/test_announcements.py::test_email_goes_once_to_the_targeted_space_managers"

RULES = (
    ("access-status-signal", r"^apps/(accounts/admin\.py::UserAdmin\.(restrict|restore)_access|admin_api/views_user_access\.py|accounts/staff_account_lifecycle\.py::(enable_account|restore_standing|record_in_spaces))",
     "605(a) access_status restricted/restored: the pre/post_save signal in accounts/authority_notice_signals.py queues the receipt-backed security mail",
     ("access_restricted", "access_restored"), (ACCESS, '"access_restricted"', "count() == 1", "pytest.raises(RuntimeError)")),
    ("mfa-changed-signal", r"^apps/accounts/(passkeys/services\.py::(finish_registration|remove)|mfa_reset\.py::reset)",
     "605(a) MFA change: security_signals.send_mfa_changed connects the mfa_changed alert (login_risk_signals)",
     ("security_mfa_changed",), (MFA, 'kind="mfa_changed").count() == 1', "send_mfa_changed")),
    ("org-authority-model-seam", r"^apps/organizations/(member_leave\.py::leave_organization|services_governance\.py::(delete_organization|update_membership))",
     "605(a) governance loss: organizations/authority_notices model signals queue the authority_changed receipt mail",
     ("authority_changed", "member_departed"), (ORG, '"authority_changed"', "before + 2", 'recipient=invitee).count() == 1')),
    ("kiosk-replay-loans", r"^apps/hardware_requests/(kiosk_online_commands\.py::(execute|work_package)|return_helpers\.py::_set_link_outcome)",
     "kiosk/device replay executes the shared issue/return commands whose loan confirmation producer fires once per outcome",
     ("issued", "returned"), (LOAN_KIOSK, "real_issued", "real_returned", "first.data == replay.data")),
    ("hosting-invited-submission", r"^apps/hosting_requests/workflow\.py::submit_invited",
     "submitting an invited hosting request mails the superadmins through hosting_requests.notifications.schedule_new",
     ("hosting_request_new",), (HOSTING, "hosting_request_new")),
    ("passkey-login-alert", r"^apps/accounts/passkeys/assertion\.py::finish_login",
     "605(a) new-device sign-in through a passkey: the shared security alert seam fires once per device",
     ("security_login_new_device",), (PASSKEY, '"alert-passkey"', "alert_once")),
    ("password-change-alert", r"^apps/accounts/views_password\.py::ChangePasswordView\.post",
     "605(a) password change: the password_changed security alert fires and the changing device is kept",
     ("security_password_changed",), (PASSWORD, 'kind="password_changed"', "revoked_at is not None")),
    ("control-password-alert", r"^apps/accounts/control_password\.py::ControlPasswordChangeView\.form_valid$",
     "a password changed under /control/ ends the sessions and alerts its owner through security_alerts.password_changed",
     ("security_password_changed",), (CONTROL_PASSWORD, 'kind="password_changed").count() == 1', '"user.password_changed"')),
    ("control-password-set-alert", r"^apps/accounts/control_password\.py::password_was_set$",
     "a superadmin who sets a password under /control/ ends that person's sessions and alerts them through security_alerts.password_changed",
     ("security_password_changed",), (CONTROL_PASSWORD_SET, "password_was_set", "steps ==")),
    ("request-submission-entrypoints", r"^apps/hardware_requests/contextual_equipment_views\.py::Contextual(Self|Staff)View\.post",
     "contextual self/staff submission enters request_submission_locked, whose submitted producer fans out once",
     ("submitted",), (SUBMIT, "len(calls) == 1", '"submitted"')),
    ("space-control-transitions", r"^apps/space_controls/services_access\.py::(suspend|unsuspend|lift_read_only)",
     "platform control transitions mail the space's managers through the receipt-backed governance source",
     ("space_suspended", "space_unsuspended", "space_read_only_lifted"), (CONTROLS, "count() == 1", '"platform"')),
    ("organization-review-decision", r"^apps/organizations/services_review\.py::decide",
     "an organization review decision mails the creator through notifications_review.notify_decision",
     ("organization_review_approved",), (REVIEW, 'event="organization_review_approved"', "prepare(decision) is True")),
    ("platform-announcement-mail", r"^apps/space_controls/announcements\.py::_claim_sends$",
     "a due platform announcement mails the targeted spaces' managers once as fixed-stream platform mail (event platform_announcement)",
     ("platform_announcement",), (ANNOUNCE, '{"announcements": 1}', '{"announcements": 0}')),
    ("machines-session-charge-notice", r"^apps/machines/(sessions_billing\.py::raise_charge|sessions_service\.py::confirm)$",
     "decision 620: a machine-session debt is created through raise_priced(create=create_payment), whose seam sends the payer's charge_raised notice (the graph cannot see the callable argument)",
     ("charge_raised",), (SESSION_CHARGE, '"charge_raised"', "SessionRefused", "== [w.member.pk]")),
)

from tests.census.families_events_notify_census_D15 import ROWS as _EVENTS  # noqa: E402  (decision 626)

RULES = RULES + _EVENTS

from tests.census.families_notify_join_census_D15 import RULES as _JOIN  # noqa: E402  (INTEGRATE-2)

RULES = RULES + _JOIN

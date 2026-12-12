"""Edit-flow registry for the `notifications` module (decision 1123). GENERATED-SEED: promote `seen` evidence
into `states`/`roles`/`tenancy` as the FLOW lane reviews it; missing states count as uncovered."""
from tests.flows.matrix_kit import E

EDIT_FLOW_MATRIX = {
    ("admin-space-notice", "DELETE"): E(
        "SpaceNotice", states={s: ["tests/comp4/test_flow_member_notice_states.py::test_removing_twice_is_200_and_keeps_the_first_stamp_and_audit_entry"] for s in ("scheduled", "live", "ended", "removed")},
        roles=["tests/comp4/test_flow_member_notice_states.py::test_member_and_anonymous_cannot_edit_or_remove_and_nothing_changes"], tenancy=["tests/comp4/test_notice_board.py::test_staff_without_the_action_get_403_and_outsiders_404"]),
    ("admin-space-notice", "PATCH"): E(
        "SpaceNotice", states={s: ["tests/comp4/test_flow_member_notice_states.py::test_patch_in_each_state_edits_live_scheduled_and_ended_and_refuses_removed"] for s in ("scheduled", "live", "ended", "removed")},
        roles=["tests/comp4/test_flow_member_notice_states.py::test_member_and_anonymous_cannot_edit_or_remove_and_nothing_changes"], tenancy=["tests/comp4/test_notice_board.py::test_staff_without_the_action_get_403_and_outsiders_404"]),
    ("admin-space-notice-image", "DELETE"): E(
        "generic",
    ),
    ("admin-space-notice-image", "POST"): E(
        "generic",
    ),
    ("admin-space-notices", "POST"): E(
        "generic",
        states={"live": ["tests/comp4/test_notice_image.py::test_detach_audits_and_the_page_builder_frees_the_bytes_once", "tests/comp4/test_notice_image.py::test_members_only_picture_is_never_public_and_everyone_picture_is", "tests/comp4/test_notice_image.py::test_picture_follows_the_notice_window_removal_and_outsiders"], "closed_or_archived": ["tests/p3_review/test_event_notice_lifecycle.py::test_approval_is_invalidated_by_registration_cancellation"]},
        roles=["tests/comp4/test_notice_image.py::test_the_page_builder_cannot_delete_or_collect_a_picture_a_notice_shows"],
    ),
    ("broadcast-create", "POST"): E(
        "generic",
    ),
    ("browser-alert-subscriptions", "DELETE"): E(
        "generic",
    ),
    ("browser-alert-subscriptions", "POST"): E(
        "generic",
        states={"live": ["tests/l2_local/test_browser_alerts.py::test_opt_in_is_404_while_off_or_unconfigured_and_stores_secrets_encrypted"]},
        tenancy=["tests/l2_local/test_browser_alerts.py::test_opt_in_is_404_while_off_or_unconfigured_and_stores_secrets_encrypted"],
    ),
    ("browser-firebase-challenge", "DELETE"): E(
        "generic",
    ),
    ("browser-firebase-challenge", "POST"): E(
        "generic",
    ),
    ("browser-firebase-confirm", "POST"): E(
        "generic",
    ),
    ("browser-firebase-global-may-resume", "POST"): E(
        "generic",
    ),
    ("browser-firebase-may-resume", "POST"): E(
        "generic",
    ),
    ("inbox-read-all", "POST"): E(
        "generic",
    ),
    ("member-preferences", "PATCH"): E(
        "generic",
        states={"live": ["tests/test_notification_review_f2.py::test_preferences_cannot_enable_a_family_whose_domain_module_is_off", "tests/test_personal_inbox_f2.py::test_preference_update_is_audited_and_cannot_enable_a_tenant_disabled_channel"], "closed_or_archived": ["tests/test_notification_review_f2.py::test_revoked_personal_membership_is_not_restored_by_delegated_staff_actions"]},
        roles=["tests/test_notification_review_f2.py::test_preferences_cannot_enable_a_family_whose_domain_module_is_off", "tests/test_personal_inbox_f2.py::test_preference_update_is_audited_and_cannot_enable_a_tenant_disabled_channel"],
        tenancy=["tests/test_personal_inbox_f2.py::test_preference_update_is_audited_and_cannot_enable_a_tenant_disabled_channel"],
    ),
    ("member-space-notice-dismiss", "POST"): E(
        "SpaceNotice", states={"scheduled": ["tests/comp4/test_flow_member_notice_states.py::test_dismissing_a_notice_the_member_cannot_see_is_404_and_stores_nothing"], "live": ["tests/comp4/test_notice_board.py::test_member_sees_only_live_undismissed_and_dismissal_is_personal"],
                               "ended": ["tests/comp4/test_flow_member_notice_states.py::test_dismissing_a_notice_the_member_cannot_see_is_404_and_stores_nothing"], "removed": ["tests/comp4/test_flow_member_notice_states.py::test_dismissing_a_notice_the_member_cannot_see_is_404_and_stores_nothing"]},
        roles=["tests/comp4/test_notice_board.py::test_non_members_and_other_spaces_cannot_read_the_member_board"],
        tenancy=["tests/comp4/test_notice_board.py::test_non_members_and_other_spaces_cannot_read_the_member_board"]),
    ("notifications-read", "POST"): E(
        "generic",
    ),
    ("notifications-read-all", "POST"): E(
        "generic",
    ),
    ("one-click-unsubscribe", "POST"): E(
        "generic",
        states={"live": ["tests/notifications/test_mail_unsubscribe_delivery_cx4.py::test_broadcast_unsubscribe_link_redirects_to_the_exact_confirm_url_and_is_tenant_local", "tests/test_email_preferences_f2.py::test_signed_one_click_needs_no_login_and_only_mutes_its_bound_family", "tests/test_email_preferences_f2.py::test_signed_unsubscribe_cannot_mutate_a_frozen_tenant"], "closed_or_archived": ["tests/test_email_preferences_f2.py::test_unsubscribe_refuses_forged_expired_wrong_salt_and_missing_form_value"]},
        roles=["tests/test_email_preferences_f2.py::test_signed_unsubscribe_cannot_mutate_a_frozen_tenant"],
        tenancy=["tests/notifications/test_mail_unsubscribe_delivery_cx4.py::test_broadcast_unsubscribe_link_redirects_to_the_exact_confirm_url_and_is_tenant_local", "tests/test_email_preferences_f2.py::test_signed_unsubscribe_cannot_mutate_a_frozen_tenant"],
    ),
}

from .makerspaces_gmem3 import apply as _gmem3; _gmem3(EDIT_FLOW_MATRIX)  # GAP-MEMBER3 (1150)  # noqa: E402,E702

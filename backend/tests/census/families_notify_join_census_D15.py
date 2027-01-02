"""DECLARED notify families for the join/completeness lanes (INTEGRATE-2): producers the call graph cannot classify."""
ACCOUNT_MAIL = "tests/payments/test_account_change_mail_unit.py::test_one_mail_per_reader_hangs_on_one_receipt"
ACCOUNT_CHANGE = "tests/payments/test_account_change_mail_unit.py::test_a_change_queues_the_mail_in_the_change_and_the_app_notice_after_it"
TAGOUT = "tests/machines/test_tagout_notifications_c3.py::test_tag_out_and_release_each_notify_staff_once_and_a_refusal_notifies_none"

RULES = (
    ("machine-tagout-notice", r"^apps/machines/tagout\.py::tag_out$",
     "COMP-3: tagging a machine out emits the space's staff alert through notification_catalog_safety.notify_tagout (the notice "
     "is a staff-inbox alert keyed safety.tagout_started, outside the member event catalogue)",
     ("safety.tagout_started",), (TAGOUT, '"safety.tagout_started"', "emitted == []", "len(emitted) == 1")),
    ("payment-account-change-mail", r"^apps/payments/account_change_mail\.py::_queue_space$",
     "decision 2425: a change of the account or details that money goes through is mailed to each reader through platform "
     "mail, one receipt for all (platform.payment_account_changed, outside the member event catalogue)",
     ("payment_account_changed",), (ACCOUNT_MAIL, "mail._queue_space", "[1, 2]", "mail.SOURCE in SOURCES")),
    ("payment-account-change-writers",
     r"^apps/(admin_api/views_membership_plans\.py::MembershipPlanListCreateView\.post|makerspaces/member_units\.py::(create|update)_unit"
     r"|managed_hosting/views_platform\.py::BillingSettingsView\.patch|payments/connect\.py::rollback_oauth_mapping"
     r"|payments/admin\.py::(MakerspacePaymentSettingsAdmin|PlatformStripeConnectSettingsAdmin)\.save_model"
     r"|payments/views_billing\.py::BillingSettingsView\.patch|payments_rail/views_connect\.py::StripeConnectCallbackView\.get)$",
     "decision 2425: when this write moves where or how money is paid, it queues the account-change mail in the same change "
     "and the in-app warning after it, so the other payment managers are told (the actor is not the only affected party)",
     ("payment_account_changed",), (ACCOUNT_CHANGE, "notice.space_account_changed", "queued.assert_called_once_with", "told.assert_not_called()")),
)

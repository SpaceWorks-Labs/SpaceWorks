"""DECLARED notify families for the join/completeness lanes (INTEGRATE-2): producers the call graph cannot classify."""
ACCOUNT_MAIL = "tests/payments/test_account_change_mail_unit.py::test_one_mail_per_reader_hangs_on_one_receipt"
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
)

"""Edit-flow registry for the `payments` module (decision 1123). Re-covered by RECOVER-MONEY (decision 1217): every
citation names a test that drives the route (webhooks, the billing command), in the cell's own state."""
from tests.flows.matrix_kit import E

_PROVIDER = "A provider callback authenticated by the provider's signature over the payload: no user or role exists to refuse."
_COMMAND = "A management command run by the operator or the scheduler: no request actor, so no role family."
_RAIL = "tests/payments/test_recover_money_rail_1_0_0.py::"

EDIT_FLOW_MATRIX = {
    ("price-drop-open-item-settle", "POST"): E(
        "generic",
        states={"live": ["tests/flows/test_d11_writes_g.py::test_a_finance_approver_settles_an_open_price_drop_item_once"],
                "closed_or_archived": ["tests/flows/test_d11_writes_g.py::test_a_closed_space_refuses_the_write[price-drop-open-item-settle-post-archived]"]},
        roles=["tests/census/test_lending_money_roles_census_D07.py::test_lending_and_money_route_admits_exactly_its_roles[price-drop-open-item-settle-POST]"],
        tenancy=["tests/flows/test_d11_writes_g.py::test_a_price_drop_item_is_not_settled_by_outsiders"],
    ),
    ("command", "issue_missing_bills"): E(
        "Command",
        states={
            "run": ["tests/billing_docs/test_r1_charge_hook.py::test_sweeper_recovers_a_failed_bill_once_and_command_uses_the_same_service"],
            "rerun_idempotent": ["tests/billing_docs/test_r1_charge_hook.py::test_sweeper_recovers_a_failed_bill_once_and_command_uses_the_same_service"],
        },
        na={"roles": _COMMAND},
        tenancy=["tests/payments/test_recover_money_closed_states_1_0_0.py::test_issue_missing_bills_command_only_touches_the_space_it_is_given"],
    ),
    ("razorpay-webhook", "POST"): E(
        "generic",
        states={
            "live": ["tests/payments/test_razorpay_settlement.py::test_a_verified_paid_event_settles_the_matching_payment",
                     "tests/payments/test_razorpay_settlement.py::test_replaying_the_same_event_settles_only_once"],
            "closed_or_archived": ["tests/payments/test_archived_space_payments.py::test_razorpay_webhook_settles_after_archival",
                                   "tests/payments/test_razorpay_settlement.py::test_a_paid_event_for_a_terminal_payment_is_audited_not_reapplied"],
        },
        na={"roles": _PROVIDER},
        tenancy=[_RAIL + "test_razorpay_event_for_another_spaces_charge_changes_nothing",
                 _RAIL + "test_razorpay_webhook_for_an_unknown_space_code_is_refused_and_a_bad_signature_changes_nothing"],
    ),
    ("stripe-webhook", "POST"): E(
        "generic",
        states={
            "live": ["tests/modules/test_offstate_money.py::test_payments_off_still_lets_the_webhook_settle_an_existing_charge",
                     "tests/payments/test_models.py::test_webhook_rejects_an_unconfigured_makerspace_without_creating_settings",
                     "tests/payments/test_models.py::test_webhook_rejects_invalid_signature"],
            "closed_or_archived": ["tests/payments/test_archived_space_payments.py::test_raw_stripe_webhook_settles_after_archival"],
        },
        na={"roles": _PROVIDER},
        tenancy=[_RAIL + "test_stripe_event_for_another_spaces_checkout_changes_nothing_and_the_home_one_settles"],
    ),
}

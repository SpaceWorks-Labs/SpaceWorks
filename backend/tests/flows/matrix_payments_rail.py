"""Edit-flow registry for the `payments_rail` module (decision 1123). Re-covered by RECOVER-MONEY (decision 1217)."""
from tests.flows.matrix_kit import E

_RAIL = "tests/payments/test_recover_money_rail_1_0_0.py::"

EDIT_FLOW_MATRIX = {
    ("stripe-connect-webhook", "POST"): E(
        "generic",
        states={
            "live": ["tests/payments/test_connect.py::test_connect_webhook_verifies_platform_secret_and_routes_snapshot"],
            "closed_or_archived": [_RAIL + "test_connect_event_for_another_spaces_checkout_changes_nothing_and_the_home_one_settles"],
        },
        na={"roles": "A provider callback authenticated by the platform webhook secret: no user or role exists to refuse."},
        tenancy=[_RAIL + "test_connect_event_for_another_spaces_checkout_changes_nothing_and_the_home_one_settles"],
    ),
}

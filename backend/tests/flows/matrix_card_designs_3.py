"""Edit-flow registry for the `card_designs` module (part 3/3) (decision 1123), promoted by EVT-GAP-CD: every cited node id
is a test that proves the cell; N/A cells carry a reason."""
from tests.flows.matrix_kit import E

EDIT_FLOW_MATRIX = {
    ('member-guest-pass-wallet', 'POST'): E(
        'generic',
        states={'live': ['tests/l3_local/test_guest_pass_wallet_223.py::test_google_link_is_a_signed_jwt_with_minimal_content'], 'closed_or_archived': ['tests/l3_local/test_guest_pass_wallet_223.py::test_a_revoked_pass_cannot_go_into_a_wallet_and_its_qr_stops_scanning']},
        roles=['tests/card_designs/test_flow_cd_guest_wallet.py::test_only_the_holder_gets_a_wallet_link_and_everyone_else_sees_the_same_404', 'tests/l3_local/test_guest_pass_wallet_223.py::test_only_the_holder_may_ask_and_a_tampered_download_link_is_404'],
        tenancy=['tests/card_designs/test_flow_cd_guest_wallet.py::test_only_the_holder_gets_a_wallet_link_and_everyone_else_sees_the_same_404'],
    ),
    ('wallet-apple-log', 'POST'): E(
        'generic',
        states={'live': ['tests/card_designs/test_flow_cd_wallet_routes.py::test_the_apple_log_endpoint_accepts_and_drops_everything_without_a_token']},
        na={'closed_or_archived': 'The log endpoint has no object: it accepts and drops every post, so there is no archived state.', 'roles': 'Public by design (Apple devices call it with no account); nothing is stored, logged or audited.', 'tenancy': 'No object id in the path and nothing is read or written.'},
    ),
    ('wallet-apple-registration', 'DELETE'): E(
        'generic',
        states={'live': ['tests/card_designs/test_wallet_device_audit.py::test_register_refresh_and_unregister_are_each_audited'], 'closed_or_archived': ['tests/card_designs/test_flow_cd_wallet_routes.py::test_register_and_unregister_still_work_for_a_pass_whose_card_was_revoked']},
        roles=['tests/card_designs/test_wallet_device_audit.py::test_a_wrong_token_changes_and_audits_nothing', 'tests/card_designs/test_flow_cd_wallet_routes.py::test_a_token_opens_only_its_own_pass_and_a_missing_or_malformed_header_is_401'],
        tenancy=['tests/card_designs/test_flow_cd_wallet_routes.py::test_a_token_opens_only_its_own_pass_and_a_missing_or_malformed_header_is_401'],
    ),
    ('wallet-apple-registration', 'POST'): E(
        'generic',
        states={'live': ['tests/card_designs/test_wallet_device_audit.py::test_register_refresh_and_unregister_are_each_audited'], 'closed_or_archived': ['tests/card_designs/test_flow_cd_wallet_routes.py::test_register_and_unregister_still_work_for_a_pass_whose_card_was_revoked']},
        roles=['tests/card_designs/test_wallet_device_audit.py::test_a_wrong_token_changes_and_audits_nothing', 'tests/card_designs/test_flow_cd_wallet_routes.py::test_a_token_opens_only_its_own_pass_and_a_missing_or_malformed_header_is_401'],
        tenancy=['tests/card_designs/test_flow_cd_wallet_routes.py::test_a_token_opens_only_its_own_pass_and_a_missing_or_malformed_header_is_401'],
    ),
}

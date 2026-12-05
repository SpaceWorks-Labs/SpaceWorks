"""Edit-flow registry for the `oauth2_provider` module (decision 1123). GENERATED-SEED: promote `seen` evidence
into `states`/`roles`/`tenancy` as the FLOW lane reviews it; missing states count as uncovered."""
from tests.flows.matrix_kit import E

EDIT_FLOW_MATRIX = {
    ("control-action", "oauth2_provider.accesstoken.revoke_tokens"): E(
        "AdminAction",
        seen=["tests/r4_local/test_credentials_hardening.py::test_control_token_rows_are_view_only"],
    ),
    ("control-action", "oauth2_provider.refreshtoken.revoke_tokens"): E(
        "AdminAction",
        seen=["tests/r4_local/test_credentials_hardening.py::test_control_token_rows_are_view_only"],
    ),
}


from .member_gap_gmem import apply as _apply_gmem  # noqa: E402

_apply_gmem(EDIT_FLOW_MATRIX)

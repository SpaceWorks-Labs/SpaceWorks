"""GAP-MEMBER2 promotion of the seeded entries of accounts, apiclients, integrations, analytics and the admin_api
api / email / notification families (decisions 1150, 1168, 1172).

Merge semantics: ``apply`` only fills cells that are still UNCOVERED, so evidence an earlier lane reviewed is never
overwritten and each owner file keeps the single key. Roles and tenancy come from the sweep
``test_role_sweep_gmem.py`` (exact challenge for anonymous, pinned refusal for a plain member, foreign space id equal to
unknown space id) or from a reviewed N/A reason; states come from the ``STATES`` table. Not named ``matrix_*``.
"""
from __future__ import annotations

from .matrix_kit import UNCOVERED
from .member_gap_gmem_data import ROLES_TENANCY, STATES, ROLE_EXTRA, TENANCY_EXTRA

_SW = "tests/flows/test_role_sweep_gmem.py::"
ANON = _SW + "test_anonymous_gets_the_exact_challenge_on_every_authenticated_route"
MEMBER = _SW + "test_a_plain_member_is_refused_before_the_body_is_read_on_every_staff_route"
FOREIGN = _SW + "test_a_foreign_space_id_answers_exactly_like_an_unknown_one"
NA = {
    "PUB": "Public route by design: the signed provider payload, token or credential in the request is the gate; there is no role.",
    "PUBT": "Public route: the credential or provider payload resolves the one row; there is no caller-chosen tenant id to swap.",
    "SELF": "Acts on the signed-in account only; the path carries no foreign id, so there is nothing to swap.",
    "GLOBAL": "Deployment-level superadmin object; there is no tenant id in the path and every other actor is refused by the role family.",
}
_RT = {(n, m): (r, t) for n, m, r, t in ROLES_TENANCY}
CREATE_NA = "Creates a new row: there is no existing object whose closed state could differ."


def _fill(entry, key):
    roles_k, ten_k = _RT.get(key, (None, None))
    states, na = dict(entry["states"]), dict(entry["na"])
    live, closed = STATES.get(key, (None, None))
    if entry["object"] == "generic":
        for state, nodes in (("live", live), ("closed_or_archived", closed)):
            if nodes and states.get(state, UNCOVERED) == UNCOVERED:
                states[state] = list(nodes)
                na.pop(state, None)
        if key in STATES and closed is None and states.get("closed_or_archived", UNCOVERED) == UNCOVERED:
            na["closed_or_archived"] = CREATE_NA
    roles, tenancy = entry["roles"], entry["tenancy"]
    if roles == UNCOVERED and "roles" not in na:
        if roles_k == "PUB":
            na["roles"] = NA["PUB"]
        elif roles_k == "ANON":
            roles = [ANON, *ROLE_EXTRA.get(key, [])]
        elif roles_k == "ANON+MEMBER":
            roles = [ANON, MEMBER, *ROLE_EXTRA.get(key, [])]
        elif key in ROLE_EXTRA:
            roles = list(ROLE_EXTRA[key])
    if tenancy == UNCOVERED and "tenancy" not in na:
        if ten_k in NA:
            na["tenancy"] = NA[ten_k]
        elif ten_k == "FOREIGN":
            tenancy = [FOREIGN, *TENANCY_EXTRA.get(key, [])]
        elif key in TENANCY_EXTRA:
            tenancy = list(TENANCY_EXTRA[key])
    for state in list(na):
        if state in states and states[state] != UNCOVERED:
            na.pop(state)
    return {**entry, "states": states, "na": na, "roles": roles, "tenancy": tenancy}


def apply(matrix):
    """Fill the still-open cells of this module's keys that live in ``matrix``."""
    for key in set(_RT) | set(STATES):
        if key in matrix:
            matrix[key] = _fill(matrix[key], key)
    from .member_gap_gm2b import apply as apply_gm2b  # GAP-MEMBER2B: commands, control actions, protocol routes

    apply_gm2b(matrix)

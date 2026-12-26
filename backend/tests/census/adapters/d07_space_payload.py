"""What each role reads of one space's settings (GET admin/makerspaces/<pk>).

Every role with `view_inventory` opens the row. The mail account, the domain proof and the public API key are for the
role that manages the space; the others must not receive them, not even empty.
"""
ROUTE = ("admin-makerspace", "GET")
MANAGER_ONLY = frozenset({
    "smtp_host", "smtp_username", "domain_verification_token", "domain_verification_record", "public_api_key",
})


def contract_for(op, contract, actions):
    if (op.bare_name, op.method) != ROUTE or "manage_makerspace" in actions:
        return contract
    status, code, fields = contract
    return status, code, tuple(name for name in fields if name not in MANAGER_ONLY)


def assert_projection(op, response, actions):
    if (op.bare_name, op.method) != ROUTE:
        return
    expected = MANAGER_ONLY if "manage_makerspace" in actions else frozenset()
    assert MANAGER_ONLY & response.data.keys() == expected, (op.key, sorted(actions))

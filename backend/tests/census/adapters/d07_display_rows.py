"""presence.DisplayScreen through its real writer (the token digest is writer-owned, never invented)."""

LABELS = frozenset({"presence.DisplayScreen"})


def display_row(model, world):
    """A staff-provisioned screen: `display_pairing.provision` mints the secret, its digest and the audit row."""
    from apps.presence import display_pairing
    row, _secret = display_pairing.provision(world.actor, world.space, {"name": "D07 screen"})
    return row

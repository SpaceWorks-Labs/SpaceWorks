"""The /control/ entry point for hosting-request approval (decision 295)."""

from apps.space_controls import onboarding


def approve_and_create(actor, row_id):
    """Return the approved request and its new space."""
    row, space, _ = onboarding.approve(actor, row_id, from_control=True)
    return row, space

"""Shared notification transport policy."""

# Native push children and the canonical envelope worker share this retry budget.
ENVELOPE_DELIVERY_MAX_ATTEMPTS = 4

# The legacy staff-room fan-out and the operations adapter address these same channels.
STAFF_ROOM_FANOUT_CHANNELS = ("telegram", "slack", "mattermost", "discord", "webhook")

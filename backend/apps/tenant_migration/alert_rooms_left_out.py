"""Alert rooms that stay on the old server when a space moves.

A Slack, Mattermost, Discord or signed-webhook room is its secret web address, and an archive never carries a
secret. Such a room gets no row here, nor does any row that points at it, and the report names it, so that
somebody can enter it again. A Telegram room holds no secret: it travels, switched off.
"""

ROOM = "integrations.NotificationDestination"


def has_secret_address(row):
    from apps.integrations.models_destinations import WEBHOOK_CHANNELS

    return row.get("channel") in {channel.value for channel in WEBHOOK_CHANNELS}


def left_out(archive):
    """``{label: archived ids}``, in the shape of `organization_links.left_out`."""
    ids = {str(row["id"]) for row in archive.rows(ROOM) if has_secret_address(row)}
    return {ROOM: ids} if ids else {}


def named(rows):
    """What a report says of them: the channel and the name staff gave the room, never an address."""
    return sorted(({"channel": row["channel"], "label": row["label"]} for row in rows if has_secret_address(row)),
                  key=lambda room: (room["channel"], room["label"]))


def report_lines(rooms):
    """Lines for the person at the command line, or nothing when every room travels."""
    if rooms:
        yield ("Alert rooms that did not move, because their web address is a secret. "
               "Enter them again under Alert rooms:")
    for room in rooms or ():
        yield f"- {room['channel']}: {room['label']}"

"""A phone push whose worker stopped, or whose space closed, before every device was reached."""
from datetime import timedelta

RESUME_WITHIN = timedelta(hours=6)  # after this the notice is old news; the inbox entry still tells it


def resume(row, now):
    """Give an expired push claim back, so the devices not reached yet get the message: every device that was called has
    a recorded answer, so none can get it twice. False leaves the claim to be held as unknown."""
    if row.channel != "native_push" or row.claim_until <= now - RESUME_WITHIN:
        return False
    if row.push_children.filter(status__in=("sending", "held")).exists():
        return False
    row.claim_until = None
    return True

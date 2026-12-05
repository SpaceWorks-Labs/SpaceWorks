"""Decision 977: the "Who can volunteer" gate shared by crew sign-up and volunteer role applications.

Default and per-posting override live in the space's eligibility settings (area `volunteering`, item `role:<posting id>`).
No stored rule means the existing event audience gates alone decide, exactly as before.
"""


def require_volunteer_eligibility(actor, makerspace, posting_id=None):
    from apps.groupings.eligibility import require
    require(actor, makerspace, "volunteering", f"role:{posting_id}" if posting_id else "", {"purpose": "event"})

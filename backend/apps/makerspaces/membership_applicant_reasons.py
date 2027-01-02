"""Who reads the exact reason why an application cannot go on.

`lending_privacy` asks for a membership in the reader's unit, which an applicant does not have yet. The application
itself carries the unit: the server resolves it (an invitation's unit wins over the applicant's choice), it decides
which unit manager may approve, and activation places the new member there (`membership_join_units`).
"""
from apps.accounts.rbac import Action
from apps.makerspaces.member_unit_scope import is_narrowed, request_in_scope


def reader_of_applicant(actor, row, *, outside):
    """The viewer for `refusals_about`: None (exact) for a manager limited to a unit who may approve this application,
    otherwise `actor`. `outside(actor, row, user)`: is the applicant a member of another unit already? Then not."""
    from apps.hardware_requests.lending_privacy import may_see_rules
    space_id = row.makerspace_id
    decides = (may_see_rules(actor, space_id) and is_narrowed(actor, space_id, Action.MANAGE_MEMBERS)
               and request_in_scope(actor, row, Action.MANAGE_MEMBERS) and not outside(actor, row, row.user))
    return None if decides else actor

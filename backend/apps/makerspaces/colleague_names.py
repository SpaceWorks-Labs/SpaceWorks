"""Decision 2304: a history names a colleague only to someone who may know them.

Staff limited to one unit do not see staff of other units (decision 2240). A history keeps such an entry, and says
"A colleague" where the name would stand.
"""
from django.utils.translation import gettext

from .staff_limits import visible_user_ids


def knower(actor, space_id, action):
    """A function (user id) -> whether the actor may know that person. The unit question is asked once, here."""
    allowed = visible_user_ids(actor, space_id, action)
    return lambda user_id: allowed is None or user_id is None or user_id == actor.pk or user_id in allowed


def namer(actor, space_id, action):
    """A function (user, name) -> the name the actor may read."""
    knows = knower(actor, space_id, action)
    return lambda user, name: name if user is None or knows(user.pk) else gettext("A colleague")


def name_rows(rows, data, name_for, person, field):
    """One serialized page with `field` of each row passed through `name_for`; `person` is the model's own field."""
    for row, item in zip(rows, data):
        item[field] = name_for(getattr(row, person), item[field])
    return data

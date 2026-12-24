"""Decision 2304: a history names a colleague only to someone who may know them.

Staff limited to one unit do not see staff of other units (decision 2240). A history keeps such an entry, and says
"A colleague" where the name would stand.
"""
from django.utils.translation import gettext

from .staff_limits import visible_user_ids


def namer(actor, space_id, action):
    """A function (user, name) -> the name the actor may read. The unit question is asked once, here."""
    allowed = visible_user_ids(actor, space_id, action)

    def name_for(user, name):
        if user is None or allowed is None or user.pk == actor.pk or user.pk in allowed:
            return name
        return gettext("A colleague")
    return name_for

"""Decision 2304: a history names a colleague only to someone who may know them.

Staff limited to one unit do not see staff of other units (decision 2240). A history keeps such an entry, and says
"A colleague" where the name would stand.
"""
from django.db.models import Q
from django.utils.translation import gettext

from apps.accounts import rbac
from apps.makerspaces.models import MakerspaceMembership

from .staff_limits import visible_user_ids


def _staff_ids(space_id):
    return set(MakerspaceMembership.staff_tracks.filter(makerspace_id=space_id).values_list("user_id", flat=True))


class Colleagues:
    """Whom one reader may name in a list of area work (decision 2344); the unit question is asked once, here.

    `actions`: the ones that open the list; the first the reader holds decides. `members_named`: the list also names
    members, who stay named (963), so only this space's staff are hidden.
    """

    def __init__(self, actor, space_id, actions, *, members_named=False):
        action = next((action for action in actions if rbac.can(actor, action, space_id)), None)
        allowed = visible_user_ids(actor, space_id, action)
        self.limited = allowed is not None
        self._ids = allowed | {actor.pk} if self.limited else set()
        self._hidden = _staff_ids(space_id) - self._ids if self.limited and members_named else None

    def knows(self, user_id):
        if not self.limited or user_id is None:
            return True
        return user_id in self._ids if self._hidden is None else user_id not in self._hidden

    def knows_staff(self, user_id):
        """For what only staff do, so that former staff and staff through an organization are not taken for members."""
        return not self.limited or user_id is None or user_id in self._ids

    def q(self, lookup):
        """The rows whose `lookup` (an account id) the reader may know, so that a search tells no hidden name.

        Empty for an unlimited reader: join it with `&` only, because Django drops an empty side of `|`.
        """
        if not self.limited:
            return Q()
        return Q(**{f"{lookup}__in": self._ids}) if self._hidden is None else ~Q(**{f"{lookup}__in": self._hidden})


class _Nobody:
    """What is known without a reader: no name. A serializer that is not told who reads never names staff."""
    limited = True

    @staticmethod
    def knows(user_id):
        return user_id is None

    knows_staff = knows


def on_page(context, space_id, actions, *, members_named=False):
    """The `Colleagues` of one space for the reader of a serialized page, asked once and kept in its context.

    The reader is the context's `actor`, else its `request`'s user.
    """
    reader = context.get("actor") or getattr(context.get("request"), "user", None)
    if reader is None:
        return _Nobody
    kept, key = context.setdefault("_colleagues", {}), (space_id, tuple(actions), members_named)
    if key not in kept:
        kept[key] = Colleagues(reader, space_id, actions, members_named=members_named)
    return kept[key]


def staff_name(context, space_id, actions, user, name):
    """`name` of somebody who acted as staff, "A colleague" for a reader who may not know them, "" for nobody."""
    if user is None:
        return ""
    return name if on_page(context, space_id, actions).knows_staff(user.pk) else gettext("A colleague")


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

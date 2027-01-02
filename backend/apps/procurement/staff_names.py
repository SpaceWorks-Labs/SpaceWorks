"""Names of staff on to-buy items and receipts, as staff limited to one unit may read them (decision 2344)."""
from django.utils.translation import gettext

from apps.accounts import rbac
from apps.makerspaces.colleague_names import Colleagues
from apps.procurement.models import ToBuyItem

ITEM_PEOPLE = ("created_by", "purchaser")
RECEIPT_PEOPLE = ("uploaded_by",)


def colleagues(actor, item, cache):
    """Asked once per space and stream; `cache` lives as long as the page."""
    key = (item.makerspace_id, item.kind)
    if key not in cache:
        action = rbac.Action.MANAGE_PRINTING if item.kind == ToBuyItem.Kind.PRINTING else rbac.Action.EDIT_INVENTORY
        cache[key] = Colleagues(actor, item.makerspace_id, (action,))
    return cache[key]


def username(known, person):
    """For the export."""
    if person is None:
        return ""
    return person.username if known.knows(person.pk) else gettext("A colleague")


def named(context, item, row, data, people):
    """`data` = the serialized `row` (the item or its receipt), with each person and `<person>_username`."""
    request = context.get("request")
    if request is not None:
        known = colleagues(request.user, item, context.setdefault("_colleagues", {}))
        for person in people:
            if not known.knows(getattr(row, f"{person}_id")):
                data[person], data[f"{person}_username"] = None, gettext("A colleague")
    return data

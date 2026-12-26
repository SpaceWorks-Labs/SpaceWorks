"""Decision 2375: who accepted or handed out a loan is named only to staff who may know them."""
from django.utils.translation import gettext

from apps.accounts.rbac import Action
from apps.makerspaces.colleague_names import on_page

LENDING = (Action.ISSUE_REQUEST, Action.RETURN_REQUEST, Action.ISSUE_DIRECT_LOAN, Action.ASSIGN_BOX,
           Action.ACCEPT_REQUEST, Action.REJECT_REQUEST, Action.VIEW_AUDIT)


def lending_person(context, space_id, user):
    """`{username, role}` of a colleague, "A colleague" for a reader who may not know them, None for nobody."""
    if user is None:
        return None
    if on_page(context, space_id, LENDING).knows_staff(user.pk):
        return {"username": user.username, "role": user.role}
    return {"username": gettext("A colleague"), "role": ""}

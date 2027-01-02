"""Decisions 2304 and 2344: a history keeps what staff of another unit did, and says "A colleague" for who did it."""
from django.utils.translation import gettext

from apps.accounts import rbac
from apps.makerspaces.colleague_names import knower


def hide_colleagues(events, actor, space_id, *, borrower_id=None):
    """Finish one page of events: name only whom `actor` may know, and take out the account ids that decided it.

    `borrower_id` stays named: whoever may open the loan reads who borrowed it (963).
    """
    knows = knower(actor, space_id, rbac.Action.VIEW_AUDIT)

    def shown(person):
        if person is None:
            return None
        user_id = person.pop("id")
        if user_id == borrower_id or knows(user_id):
            return person
        return {"username": gettext("A colleague"), "role": ""}

    for event in events:
        detail = event["detail"]
        event["actor"] = shown(event["actor"])
        if "resolved_by" in detail:
            detail["resolved_by"] = shown(detail["resolved_by"])
        uploader = (detail.get("meta") or {}).get("uploaded_by_id")  # the audit log names who uploaded a photo by id
        if uploader != borrower_id and not knows(uploader):
            detail["meta"] = {key: value for key, value in detail["meta"].items() if key != "uploaded_by_id"}
    return events

"""Names of staff on repair issues, as staff limited to one unit may read them (decision 2344).

Staff of another unit read "A colleague". A member who reported a problem stays named, because repairs follow the
area role (963), and so does whoever the job is assigned to. In the history only the reporter can be a member.
"""
from django.utils.translation import gettext

from apps.makerspaces.colleague_names import Colleagues

from .views_common import REPAIR_BASE_ACTIONS


def named(actor, space_id, rows, data):
    """`data` = the serialized `rows` of one space; the names are changed in place."""
    known = Colleagues(actor, space_id, REPAIR_BASE_ACTIONS, members_named=True)
    if not known.limited:
        return data
    for row, item in zip(rows, data):
        assigned = {person for job in row.assignments.all()
                    for person in (job.person_id, job.contact and job.contact.person_id)}
        reporter_named = known.knows(row.reporter_id) or row.reporter_id in assigned
        if not reporter_named:
            item["reporter_name"] = gettext("A colleague")
            if "reporter_email" in item:
                item["reporter_email"] = ""
        for event, shown in zip(row.events.all(), item["events"]) if "events" in item else ():
            if not (known.knows_staff(event.actor_id) or event.actor_id in assigned
                    or reporter_named and event.actor_id == row.reporter_id):
                shown["actor_name"] = gettext("A colleague")
    return data

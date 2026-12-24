"""Decision 975: the join-order notices. To the applicant: accepted (the form is now due), the one form-due reminder
and an application put on hold. To staff: the applicant's finished form. Called from
`notifications_p2_members_bodies.request_body`. The hold note is shown to the applicant by design; it never reaches
a staff-facing body, and no answer or contact detail is ever put in a notice."""
from django.utils.translation import gettext

from apps.integrations.notification_links import local_link
from apps.makerspaces.local_time import to_local
from apps.operations.notifications_p2 import body, staff_link

OWNER_ONLY_EVENTS = frozenset({"accepted_awaiting_form", "form_reminder", "held", "refund_due"})
STAFF_ONLY_EVENTS = frozenset({"form_completed"})


def join_body(row, event):
    name = {"name": row.makerspace.name}
    link = local_link(row.makerspace, "member")
    if event == "refund_due":
        return body(gettext("Your payment will be refunded"), gettext(
            "Your membership at %(name)s could not be started. %(name)s is to refund your payment. If it does "
            "not arrive, ask them. You can apply again on a plan that is open.") % name, link)
    if event == "accepted_awaiting_form":
        text = gettext("Your request to join %(name)s was accepted. Please complete your membership form.") % name
        if row.form_due_at:
            text += "\n\n" + gettext("Please finish it by %(date)s.") % {"date": to_local(row.makerspace, row.form_due_at).date().isoformat()}
        return body(gettext("Complete your membership form"), text, link)
    if event == "form_reminder":
        return body(gettext("Your membership form is due soon"), gettext(
            "Your membership form for %(name)s is still waiting. Please complete it before it is due.") % name, link)
    if event == "held":
        text = gettext("Your membership application at %(name)s is on hold.") % name
        if row.hold_note:
            text += "\n\n" + gettext("Note from the team: %(note)s") % {"note": row.hold_note}
        return body(gettext("Your application is on hold"), text, link)
    return body(gettext("Membership form completed"), gettext(
        "Membership application #%(id)s now has its form and is waiting for review.") % {"id": row.pk},
        staff_link(row.makerspace, "members"))

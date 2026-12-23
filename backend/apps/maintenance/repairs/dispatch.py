"""Send an issue to the technicians staff picked (#98, C-4): notify only.

Staff tick one or several technicians (the area's defaults come pre-ticked). Each one is
sent the issue over email plus every chat channel they chose AND opted in to; asking
for a channel without consent refuses the whole send (`technician_no_consent`) before
anything goes out. Every single send is a `TechnicianDispatch` row shown on the issue
history: waiting, sending, delivered or failed. Only its outcome is ever updated. The technicians
are assigned to the issue; an in-house Technician then sees it under "My jobs".
"""

from django.utils.translation import gettext
from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.audit import services as audit

from apps.integrations.fanout_jobs import defer_enabled, maybe_defer, register

from . import areas, authority, channels, errors, history
from .notify import subject_label
from .services_issues import _expect, _require_manager

MAX_CONTACTS = 10
CHANNELS = ("email", "telegram", "whatsapp", "sms")
OPEN_STATES = ("triaged", "assigned", "in_progress")


def _validate_selection(contact_ids, channel_names):
    if not isinstance(contact_ids, list) or not contact_ids or len(contact_ids) > MAX_CONTACTS:
        raise ValidationError({"contact_ids": gettext('Pick one to {MAX_CONTACTS} technicians.').format(MAX_CONTACTS=MAX_CONTACTS)})
    if any(type(pk) is not int or not 0 < pk <= 9223372036854775807 for pk in contact_ids):
        raise ValidationError({"contact_ids": gettext("Choose technicians of this makerspace.")})
    if channel_names is not None and (not isinstance(channel_names, list)
                                      or any(channel not in CHANNELS for channel in channel_names)):
        raise ValidationError({"channels": gettext("Choose email, Telegram, WhatsApp or SMS.")})


def _plan(contacts, requested):
    plan = []
    for contact in contacts:
        wanted = requested if requested is not None else [
            channel for channel in (contact.channels or ["email"]) if channel == "email"
            or channels.consented(contact, channel)]
        if channels.consented(contact, "email"):
            wanted = ["email", *wanted]
        wanted = list(dict.fromkeys(wanted))
        missing = [channel for channel in wanted if not channels.consented(contact, channel)]
        if missing or not wanted:
            raise errors.no_consent(f"{contact.name} has not opted in to {', '.join(missing) or 'any channel'}.")
        plan.append((contact, wanted))
    return plan


def message(issue, note=""):
    space = issue.makerspace
    lines = [f"Repair request from {space.name} (issue #{issue.pk})", "",
             f"What: {subject_label(issue)} ({issue.get_area_display().lower()})",
             f"Problem: {issue.title}", "", issue.description[:1500]]
    if note:
        lines += ["", f"Note from the space: {str(note)[:500]}"]
    lines += ["", f"Please reply to {space.name} directly to arrange a visit."]
    return "\n".join(lines)


def _plan_rows(actor, issue, *, contact_ids, channel_names=None, note=""):
    """Validate and record one waiting row per send. Short transaction, no provider call."""
    from apps.maintenance.models import IssueAssignment, TechnicianContact, TechnicianDispatch
    _validate_selection(contact_ids, channel_names)
    with transaction.atomic():
        issue = history.lock(issue)
        _require_manager(actor, issue)
        areas.require(issue.makerspace, areas.REPAIRS[issue.area])
        _expect(issue, *OPEN_STATES)
        contacts = list(TechnicianContact.objects.select_for_update(of=("self",)).select_related("person").filter(
            makerspace_id=issue.makerspace_id, pk__in=contact_ids, is_archived=False).order_by("pk"))
        if len(contacts) != len(set(contact_ids)):
            raise ValidationError({"contact_ids": gettext("Choose technicians of this makerspace.")})
        ids = []
        for contact, wanted in _plan(contacts, channel_names):
            IssueAssignment.objects.get_or_create(issue=issue, contact=contact)
            for channel in wanted:
                ids.append(TechnicianDispatch.objects.create(
                    issue=issue, contact=contact, channel=channel, sent_by=actor, status="queued").pk)
            history.step(issue, "dispatched", actor, "dispatch.sent", contact=contact, note=note,
                         meta={"contact_id": contact.pk, "channels": wanted})
        if issue.state == "triaged":
            issue.state = "assigned"
            issue.save(update_fields=["state", "updated_at"])
        audit.record(actor, "issue.dispatched", makerspace=issue.makerspace, target=issue, meta={
            "issue_id": issue.pk, "machine_id": issue.machine_id, "contacts": len(contacts), "sends": len(ids)})
    return issue, ids


def _claim(issue, pk):
    """Take one waiting row (it can be taken once) and re-check the send is still wanted."""
    from apps.maintenance.models import TechnicianDispatch
    with transaction.atomic():
        issue = history.lock(issue)
        row = TechnicianDispatch.objects.select_for_update(of=("self",)).select_related(
            "contact__person", "sent_by").filter(pk=pk, issue=issue, status="queued", provider_message_id="").first()
        if row is None:
            return None
        blocked = ""
        if issue.state not in OPEN_STATES or not areas.on(issue.makerspace, areas.REPAIRS[issue.area]):
            blocked = "issue_not_open"
        elif row.contact.is_archived or not channels.consented(row.contact, row.channel):
            blocked = "consent_withdrawn"
        elif row.sent_by is None or not authority.manages_issue(row.sent_by, issue):
            blocked = "sender_not_allowed"
        row.status, row.failure_code = ("failed", blocked) if blocked else ("sending", "")
        TechnicianDispatch.objects.filter(pk=pk).update(status=row.status, failure_code=blocked)
    row.issue = issue
    return row


def send_rows(issue, dispatch_ids, *, note=""):
    """Send each waiting row with no transaction or lock open, then record what happened to it.

    A row is claimed before its provider call, so a repeated job never sends it twice: a worker that
    died in between leaves it "sending", which staff see as not confirmed.
    """
    from apps.maintenance.models import TechnicianDispatch
    totals = {"delivered": 0, "queued": 0, "failed": 0}
    actor = None
    for pk in dispatch_ids:
        row = _claim(issue, pk)
        if row is None:
            continue
        actor = row.sent_by
        if row.status == "sending":
            outcome = channels.send(row.issue.makerspace, row.contact, row.channel, f"Repair request: {row.issue.title}",
                                    message(row.issue, note), f"repair-{row.issue_id}-{row.contact_id}-{row.channel}",
                                    dispatch_id=pk)
            row.status = "delivered" if outcome.delivered else "queued" if outcome.queued else "failed"
            # A mail worker may already have recorded the final answer; never write over it.
            TechnicianDispatch.objects.filter(pk=pk, status="sending").update(
                status=row.status, failure_code=outcome.failure_code, provider_message_id=outcome.message_id)
        totals[row.status] += 1
    if any(totals.values()):
        with transaction.atomic():
            locked = history.lock(issue)
            audit.record(actor, "dispatch.finished", makerspace=locked.makerspace, target=locked,
                         meta={"issue_id": locked.pk, "delivered": totals["delivered"],
                               "queued": totals["queued"], "failed": totals["failed"]})
    return totals


def send_planned(actor, issue, *, contact_ids, channel_names=None, note=""):
    """Plan and send in one go, where no worker exists (and for jobs queued before the two steps were split)."""
    from apps.maintenance.models import TechnicianDispatch
    issue, ids = _plan_rows(actor, issue, contact_ids=contact_ids, channel_names=channel_names, note=note)
    send_rows(issue, ids, note=note)
    return list(TechnicianDispatch.objects.filter(pk__in=ids).order_by("pk"))


# Provider calls must not sit inside the job's transaction, which would hold the makerspace lock.
send_rows.fanout_autonomous = send_planned.fanout_autonomous = True
register(send_rows)
register(send_planned)


def dispatch(actor, issue, *, contact_ids, channel_names=None, note=""):
    """Request entry: refuse a bad send immediately, record the waiting rows, then let a worker job send them."""
    _validate_selection(contact_ids, channel_names)
    if not defer_enabled():
        return send_planned(actor, issue, contact_ids=contact_ids, channel_names=channel_names, note=note)
    from apps.maintenance.models import TechnicianDispatch
    with transaction.atomic():  # the rows and the job that sends them commit together
        locked, ids = _plan_rows(actor, issue, contact_ids=contact_ids, channel_names=channel_names, note=note)
        deferred = maybe_defer(send_rows, (locked, ids), {"note": note}, feature="maintenance",
                               event="repair_dispatch")
    if not deferred:
        send_rows(locked, ids, note=note)
    return list(TechnicianDispatch.objects.filter(pk__in=ids).order_by("pk"))

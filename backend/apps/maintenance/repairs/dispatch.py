"""Send an issue to the technicians staff picked (#98, C-4): notify only.

Staff tick one or several technicians (the area's defaults come pre-ticked). Each one is
sent the issue over email plus every chat channel they chose AND opted in to; asking
for a channel without consent refuses the whole send (`technician_no_consent`) before
anything goes out. Every single send is a `TechnicianDispatch` row shown on the issue
history: waiting, sending (shown as "Not confirmed" once no answer came), delivered or failed.
Only its outcome is ever updated. While an earlier message to the same technician may still arrive
or may have arrived, sending again needs ``send_again``: a person decides it. The technicians are assigned to the issue; an in-house Technician then sees it under "My jobs".
"""

from django.utils.translation import gettext
from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.core.closing_receipt import closing_receipt
from apps.core.lock_order import lock_audited_rows
from apps.audit import services as audit

from apps.integrations.fanout_jobs import maybe_defer, register

from . import areas, authority, channels, errors, history
from .dispatch_sweep import keep_answer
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


def _refuse_repeat(issue, plan):
    """Ask first when the latest message on a chosen channel is still waiting or was never confirmed."""
    from apps.maintenance.models import TechnicianDispatch
    latest = {}
    for row in TechnicianDispatch.objects.filter(issue=issue, contact__in=[contact for contact, _ in plan]).order_by("pk"):
        latest[row.contact_id, row.channel] = row
    names = [contact.name for contact, wanted in plan
             if any(may_have_arrived(latest.get((contact.pk, channel))) for channel in wanted)]
    if names:
        raise errors.may_repeat(gettext(
            "A message to {names} may have arrived or is still waiting. Ask first, or choose to send it again."
        ).format(names=", ".join(names)))


def may_have_arrived(row):
    # "email_pending" is on rows written before a waiting message had its own state.
    return row is not None and (row.status in ("queued", "sending") or row.failure_code == "email_pending")


def _plan_rows(actor, issue, *, contact_ids, channel_names=None, note="", send_again=False, status="queued"):
    """Validate and record one waiting row per send. Short transaction, no provider call."""
    from apps.maintenance.models import IssueAssignment, TechnicianContact, TechnicianDispatch
    _validate_selection(contact_ids, channel_names)
    with transaction.atomic():
        issue = history.lock(issue)
        _require_manager(actor, issue)
        areas.require(issue.makerspace, areas.REPAIRS[issue.area])
        _expect(issue, *OPEN_STATES)
        contacts = list(lock_audited_rows(TechnicianContact.objects.select_related("person").filter(
            makerspace_id=issue.makerspace_id, pk__in=contact_ids, is_archived=False), role="write",
            of=("self",)).order_by("pk"))
        if len(contacts) != len(set(contact_ids)):
            raise ValidationError({"contact_ids": gettext("Choose technicians of this makerspace.")})
        ids, plan = [], _plan(contacts, channel_names)
        if not send_again:
            _refuse_repeat(issue, plan)
        for contact, wanted in plan:
            IssueAssignment.objects.get_or_create(issue=issue, contact=contact)
            for channel in wanted:
                ids.append(TechnicianDispatch.objects.create(
                    issue=issue, contact=contact, channel=channel, sent_by=actor, status=status).pk)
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
    totals = {"delivered": 0, "queued": 0, "sending": 0, "failed": 0}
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
            row.status = channels.status_of(outcome)
            # A space being copied or moved keeps its rows: the sweep records the answer afterwards.
            with closing_receipt(row.issue.makerspace_id) as receipt:
                # A mail worker may already have recorded the final answer; never write over it.
                if receipt.space is not None:
                    TechnicianDispatch.objects.filter(pk=pk, status="sending").update(
                        status=row.status, failure_code=outcome.failure_code, provider_message_id=outcome.message_id)
                elif row.status != "sending":
                    keep_answer(pk, row.status, outcome.failure_code, outcome.message_id)
        totals[row.status] += 1
    if any(totals.values()):
        with closing_receipt(issue.makerspace_id) as receipt:  # the messages have left
            audit.record(actor, "dispatch.finished", makerspace=receipt.space, target=issue,
                         meta={"issue_id": issue.pk, "delivered": totals["delivered"],
                               "queued": totals["queued"], "unconfirmed": totals["sending"],
                               "failed": totals["failed"]})
    return totals


def send_planned(actor, issue, *, contact_ids, channel_names=None, note=""):
    """A job queued before planning and sending were split. It sends nothing itself: the rows, the job that
    sends them and this job's own "done" commit together, so a repeat cannot send twice.

    An earlier attempt ran the old code, which may have sent before it failed and kept no row of it. Those
    messages are recorded as not confirmed and left for a person to decide.
    """
    from apps.integrations.fanout_attempt import attempts_so_far, current_envelope_id
    from apps.integrations.fanout_jobs import enqueue_job
    tried = attempts_so_far() > 1
    issue, ids = _plan_rows(actor, issue, contact_ids=contact_ids, channel_names=channel_names, note=note,
                            send_again=True, status="sending" if tried else "queued")
    if not tried:
        enqueue_job(issue.makerspace, f"{send_rows.__module__}.{send_rows.__qualname__}", (issue, ids), {"note": note},
                    feature="maintenance", event="repair_dispatch", key=f"planned:{current_envelope_id()}")


# Provider calls must not sit inside the job's transaction, which would hold the makerspace lock.
send_rows.fanout_autonomous = True
register(send_rows)
register(send_planned)


def dispatch(actor, issue, *, contact_ids, channel_names=None, note="", send_again=False):
    """Request entry: refuse a bad send immediately, record the waiting rows, then let a worker job send them."""
    _validate_selection(contact_ids, channel_names)
    from apps.maintenance.models import TechnicianDispatch
    with transaction.atomic():  # the rows and the job that sends them commit together
        locked, ids = _plan_rows(actor, issue, contact_ids=contact_ids, channel_names=channel_names, note=note,
                                 send_again=send_again)
        deferred = maybe_defer(send_rows, (locked, ids), {"note": note}, feature="maintenance",
                               event="repair_dispatch")
    if not deferred:
        send_rows(locked, ids, note=note)
    return list(TechnicianDispatch.objects.filter(pk__in=ids).order_by("pk"))

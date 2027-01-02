"""Finance-approved policy owner receives a live, redacted reviewer queue count."""
from django.utils.translation import gettext

from apps.accounts import rbac
from .notice_reviewers import reviewers, authorized
from apps.integrations.notification_outbox import emit
from apps.integrations.notification_sources import NotificationSource
from apps.makerspaces.platform import module_enabled
from apps.makerspaces.servability import is_servable
from .config_models import ReimbursementProgramme
from .person_scope import narrow
from apps.integrations.fanout_jobs import deferred_fanout


def _may_open(user, claim, event):
    """A unit-limited reviewer is not told about a claim their queue hides."""
    finance = rbac.can(user, rbac.Action.VIEW_FINANCE, event.makerspace_id)
    return narrow(type(claim).objects.filter(pk=claim.pk), user, event, finance).exists()


@deferred_fanout()
def enqueue_locked(programme, *, operation_id, kind, claim=None):
    space = programme.event.makerspace
    if not all(module_enabled(space, key) for key in ("events", "event_reimbursements")):
        return []
    event = "reimbursement." + (kind if kind in {"claim_submitted", "claim_appealed"} else "queue")
    rows = []
    for recipient in reviewers(programme, event):
        if claim is not None and (recipient.pk == claim.member_id or not _may_open(recipient, claim, programme.event)):
            continue
        revision = claim.version if claim is not None else programme.version
        context = {"event_id": programme.event_id, "kind": kind}
        if claim is not None:
            context.update(claim_id=claim.pk, claim_revision=claim.version)
        rows.append(emit(makerspace=space, recipient=recipient, feature="events", stream="events", event=event,
            audience="staff", source_kind="event.reimbursement.queue", source_id=str(programme.pk),
            revision=str(revision), subject=claim or programme, context=context,
            dedup_key=f"reimb-review:{programme.pk}:{claim.pk if claim else 0}:{revision}:{kind}:{operation_id}:{recipient.pk}",
            rendered=lambda: {"subject": gettext("Travel support review queue"),
                "text": gettext("Sign in to review the current queue."),
                "link": f"/admin/events/{programme.event_id}/reimbursements"}))
    return rows


def eligible(envelope):
    row = rbac.scope_notification_policy(ReimbursementProgramme.objects.select_related("event__makerspace"),
        makerspace_id=envelope.makerspace_id, field="event__makerspace_id").filter(pk=envelope.source_id).first()
    if (row is None or not is_servable(row.event.makerspace)
            or not all(module_enabled(row.event.makerspace, key) for key in ("events", "event_reimbursements"))
            or not authorized(envelope.recipient, row.event.makerspace, row.event)
            or envelope.recipient_id not in {user.pk for user in reviewers(row, envelope.event)}):
        return False
    if envelope.context.get("claim_id"):
        from .claim_models import ReimbursementClaim
        claim = ReimbursementClaim.objects.filter(pk=envelope.context["claim_id"], event=row.event,
            version=envelope.context["claim_revision"], state__in=("submitted", "under_review")).exclude(
                member_id=envelope.recipient_id).first()
        return claim is not None and _may_open(envelope.recipient, claim, row.event)
    return str(row.version) == envelope.revision


def work_count(programme_id, kind):
    if kind in {"claim_submitted", "claim_appealed"}:
        from .claim_models import ReimbursementClaim
        return ReimbursementClaim.objects.filter(award__request__programme_id=programme_id,
            state__in=("submitted", "under_review")).count()
    from .request_models import GrantRequest
    return GrantRequest.objects.filter(programme_id=programme_id, state__in=("requested", "waitlisted")).count()


def render(envelope):
    from apps.integrations.notification_catalog_money import render as private_template
    rendered = private_template(envelope, f"/admin/events/{envelope.context['event_id']}/reimbursements")
    if envelope.context.get("kind") == "deadline_failed":
        rendered["text"] += " " + gettext("A deadline could not be applied after several tries and will not be tried "
                                          "again. Check the queue and settle it by hand.")
        return rendered
    rendered["text"] += " " + gettext("{count} items are awaiting review.").format(
        count=work_count(envelope.source_id, envelope.context.get("kind")))
    return rendered


NOTICE_SOURCE = NotificationSource(eligible, render)

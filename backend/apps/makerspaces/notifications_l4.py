"""Release-2 L4 notices: the manual renewal reminder and the erasure decision.

Both reserve their intent inside the domain transaction (`fanout`) and re-check
eligibility at send time, like every Phase-2 adapter:

* `membership.renewal_desk` / `renewal_due` -- staff nudged this member from the renewal
  desk. The revision is the term plus the local day, so one member gets at most one
  manual reminder a day however many times staff click.
* `membership.erasure` / `erasure_approved` | `erasure_rejected` -- the decision on a
  member's per-space erasure request, to that member only; `erasure_recorded` tells them at once that staff
  recorded such a request for them, so they can withdraw one they never made (decision 2364).
* `membership.data_export` / `data_export_ready` -- the export staff prepared for this member
  is on their own Your data page (decisions 2125 and 2362: also after the membership has ended).
"""
from django.utils import timezone

from apps.integrations.email_templates_registry_helpers import bag
from apps.integrations.notification_links import local_link
from apps.integrations.notification_sources import NotificationSource, register_source
from apps.operations.notifications_p2 import fanout, revision, safe_notification, scoped, template

from .models import MakerspaceMembership, MembershipErasureRequest, MembershipTerm
from .platform import feature_enabled

REMINDER_SOURCE = "membership.renewal_desk"
ERASURE_SOURCE = "membership.erasure"
DATA_EXPORT_SOURCE = "membership.data_export"
ERASURE_EVENTS = {"erasure_approved", "erasure_rejected"}


def _load_term(envelope):
    return scoped(MembershipTerm, envelope.makerspace_id, field="membership__makerspace_id").select_related(
        "membership__makerspace", "membership__user", "plan").filter(pk=envelope.source_id).first()


def _term_body(term):
    space = term.membership.makerspace
    return template(space, "membership", "requester", "renewal_due",
                    {"makerspace": bag(name=space.name), "event_name": "renewal_due",
                     "subject": bag(id=term.membership_id, status=term.status)}, link=local_link(space, "member"))


def _reminder_eligible(envelope):
    term = _load_term(envelope)
    if term is None or envelope.event != "renewal_due" or term.status == "cancelled":
        return False
    membership = term.membership
    if (membership.user_id != envelope.recipient_id or membership.status != "active"
            or not feature_enabled(membership.makerspace, "membership.renewal_desk")
            or MembershipTerm.objects.filter(renewed_from=term).exists()):
        return False
    return envelope.revision == revision(term.pk, envelope.context.get("day", ""))


@safe_notification
def notify_renewal_reminder(term, day):
    space = term.membership.makerspace
    return fanout(row=term, space=space, feature="members", stream="membership", event="renewal_due",
                  source_kind=REMINDER_SOURCE, revision=revision(term.pk, day.isoformat()),
                  owner=term.membership.user, owner_body=_term_body(term), staff=False,
                  context={"day": day.isoformat()},
                  owner_context={"subject": bag(id=term.membership_id, status=term.status)})


def _load_erasure(envelope):
    return scoped(MembershipErasureRequest, envelope.makerspace_id).select_related(
        "makerspace", "membership__user").filter(pk=envelope.source_id).first()


def _erasure_body(row, event):
    space = row.makerspace
    link = local_link(space, "member")
    return template(space, "membership", "requester", event,
                    {"makerspace": bag(name=space.name), "event_name": event,
                     "subject": bag(id=row.pk, status=row.status), "decision": bag(note=row.decision_note)},
                    link=f"{link}/your-data" if event == "erasure_recorded" else link)


def _erasure_eligible(envelope):
    row = _load_erasure(envelope)
    if row is None or not row.membership_id or row.membership.user_id != envelope.recipient_id:
        return False
    if envelope.event == "erasure_recorded":  # nothing to withdraw once it is withdrawn or decided
        return row.status == row.Status.REQUESTED and envelope.revision == revision(row.pk, "recorded")
    if envelope.event not in ERASURE_EVENTS:
        return False
    expected = "erasure_approved" if row.status == row.Status.APPROVED else "erasure_rejected"
    return envelope.event == expected and envelope.revision == revision(row.pk, row.status)


@safe_notification
def notify_erasure_decision(row):
    event = "erasure_approved" if row.status == row.Status.APPROVED else "erasure_rejected"
    return fanout(row=row, space=row.makerspace, feature="members", stream="membership", event=event,
                  source_kind=ERASURE_SOURCE, revision=revision(row.pk, row.status),
                  owner=row.membership.user, owner_body=_erasure_body(row, event), staff=False,
                  owner_context={"subject": bag(id=row.pk, status=row.status)})


@safe_notification
def notify_erasure_recorded(row):
    return fanout(row=row, space=row.makerspace, feature="members", stream="membership", event="erasure_recorded",
                  source_kind=ERASURE_SOURCE, revision=revision(row.pk, "recorded"),
                  owner=row.membership.user, owner_body=_erasure_body(row, "erasure_recorded"), staff=False,
                  owner_context={"subject": bag(id=row.pk, status=row.status)})


def _data_export_body(membership):
    from apps.data_export.paused_download import file_path, operator_files

    space = membership.makerspace
    # A paused space has no Your data page for its members; the operator's file has a page of its own (decision 2365).
    job = operator_files().filter(makerspace_id=space.pk, requested_by_id=membership.user_id, status="available").first()
    return template(space, "membership", "requester", "data_export_ready",
                    {"makerspace": bag(name=space.name), "event_name": "data_export_ready",
                     "subject": bag(id=membership.pk, status=membership.status)},
                    link=file_path(space.pk, job.pk) if job else f"{local_link(space, 'member')}/your-data")


def _load_membership(envelope):
    return scoped(MakerspaceMembership, envelope.makerspace_id).select_related("makerspace", "user").filter(
        pk=envelope.source_id).first()


def _data_export_eligible(envelope):
    from apps.data_export.models import DataExportJob
    membership = _load_membership(envelope)
    if (membership is None or envelope.event != "data_export_ready"
            or membership.user_id != envelope.recipient_id):
        return False
    ready = scoped(DataExportJob, envelope.makerspace_id).filter(
        requested_by_id=membership.user_id, prepared_by_staff=True, status="available", expires_at__gt=timezone.now())
    return any(envelope.revision == revision(membership.pk, str(pk)) for pk in ready.values_list("pk", flat=True))


@safe_notification
def notify_data_export_ready(membership, job_id):
    return fanout(row=membership, space=membership.makerspace, feature="members", stream="membership",
                  event="data_export_ready", source_kind=DATA_EXPORT_SOURCE, revision=revision(membership.pk, job_id),
                  owner=membership.user, owner_body=_data_export_body(membership), staff=False,
                  owner_context={"subject": bag(id=membership.pk, status=membership.status)})


def register():
    register_source(REMINDER_SOURCE, NotificationSource(_reminder_eligible,
                                                        lambda envelope: _term_body(_load_term(envelope))))
    register_source(ERASURE_SOURCE, NotificationSource(
        _erasure_eligible, lambda envelope: _erasure_body(_load_erasure(envelope), envelope.event)))
    register_source(DATA_EXPORT_SOURCE, NotificationSource(
        _data_export_eligible, lambda envelope: _data_export_body(_load_membership(envelope))))

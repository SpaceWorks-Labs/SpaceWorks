"""Card notices (release 2 L3): card issued, design awaiting approval, "photo needs
update", job finished, programme decisions. All through the shared fan-out, so
preferences, consent and channels stay the resolver's job. Bodies never carry a
check-link token or any sensitive extra; links open authenticated pages.
"""
from django.utils.translation import gettext
import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.core.lock_order import enter_pii_fence, lock_domain_parent, lock_makerspaces
from apps.integrations.notification_sources import NotificationSource, register_source
from apps.makerspaces.servability import servable_queryset
from apps.operations.notifications_p2 import body, fanout, revision, safe_notification, staff_link
from apps.tenant_migration.gate_runtime import tenant_write

logger = logging.getLogger(__name__)
CARD_SOURCE, DESIGN_SOURCE, PHOTO_SOURCE, JOB_SOURCE = (
    "card_designs.card_notice", "card_designs.design", "card_designs.photo_request", "card_designs.job")
FEATURE = {"member_card": "members", "programme_card": "members", "event_card": "members"}  # one "cards" preference


def _member_link(space):
    from apps.integrations.notification_links import local_link
    return local_link(space, "member", "cards")


def _decided_text(card, values):
    """My cards lists no rejected request, so a "no" points to the staff."""
    news = gettext("There is news about your ID card request.")
    where = (gettext("Ask the staff at %(space)s for details.") % {"space": values.get("space", "Space Works")}
             if card.status == "rejected" else gettext("Open My cards for details."))
    return f"{news} {where}"


@safe_notification
def _card(kind, card_id, event, marker=""):
    from .holders import registered
    spec = registered().get(kind)
    card = spec.model().objects.filter(pk=card_id).first() if spec else None
    if card is None or not spec.account_id(card):
        return None
    from apps.accounts.models import User
    owner = User.objects.get(pk=spec.account_id(card))
    values = spec.snapshot(card)
    def copy():
        text = {"card_issued": lambda: gettext("Your card is ready. Open My cards to see, save or download it."),
                "event_card_issued": lambda: gettext("Your ID card for %(event)s is ready in My cards.")
                % {"event": values.get("event", gettext("the event"))},
                "programme_card_decided": lambda: _decided_text(card, values)}[event]()
        return body(gettext("%(space)s: your card") % {"space": values.get("space", "Space Works")}, text,
                    _member_link(card.makerspace))
    return fanout(row=card, space=card.makerspace, feature=FEATURE[kind], stream="membership", event=event,
                  source_kind=CARD_SOURCE, revision=revision(kind, card.pk, event, *([marker] if marker else [])), owner=owner,
                  owner_body=copy,
                  staff=False, context={"card_id": card.pk, "holder_kind": kind})


def card_issued(kind, card_id):
    return _card(kind, card_id, "event_card_issued" if kind == "event_card" else "card_issued")


def programme_decided(card_id, marker=""):
    """``marker`` names one decision: a card rejected and approved later tells both (d15 lead)."""
    return _card("programme_card", card_id, "programme_card_decided", marker)


def _cannot_open(design):
    """An organisation default needs approval rights in every owned space; others are not told about it."""
    if design.domain != "member_cards" or not design.organization_id:
        return ()
    from apps.accounts.models import User
    from apps.integrations.destinations import NotificationScope
    from apps.integrations.staff_notifications import staff_user_ids_for_feature

    from .approval import can_approve
    ids = staff_user_ids_for_feature(design.makerspace, "members", "card_design_pending", NotificationScope())
    return [user.pk for user in User.objects.filter(pk__in=ids) if not can_approve(user, design)]


@safe_notification
def design_awaiting_approval(approval_id):
    from .models import CardDesignApproval
    row = CardDesignApproval.objects.select_related("design__makerspace").filter(pk=approval_id).first()
    if row is None:
        return None
    space = row.design.makerspace
    return fanout(exclude_staff_ids=_cannot_open(row.design), row=row, space=space, feature="members", stream="membership", event="card_design_pending",
                  source_kind=DESIGN_SOURCE, revision=revision(row.pk, row.revision),
                  staff_body=lambda: body(
                      gettext("A card design is waiting for approval"),
                      gettext("A card design was submitted for approval. Open Member cards › Card design to review it."),
                      staff_link(space, "member-cards")))


@safe_notification
def design_withdrawn(approval_id):
    """Who asked for the approval hears that somebody else's change closed the request."""
    from .models import CardDesignApproval
    row = CardDesignApproval.objects.select_related("design__makerspace", "requested_by").filter(pk=approval_id).first()
    if row is None or row.requested_by is None:
        return None
    space = row.design.makerspace
    return fanout(row=row, space=space, feature="members", stream="membership", event="card_design_withdrawn",
                  source_kind=DESIGN_SOURCE, revision=revision(row.pk, "withdrawn"), owner=row.requested_by,
                  owner_body=lambda: body(
                      gettext("Your card design request was withdrawn"),
                      gettext("The design %(name)s was changed or published, so your approval request was withdrawn. "
                              "Open Member cards › Card design to check it.") % {"name": row.design.name},
                      staff_link(space, "member-cards")),
                  staff=False, rooms=False)


def design_published(design_id):
    """Holders see the new design the next time they open or download a card; no notice.

    Publishing an event card design issues cards to the event's confirmed registrants (Q-I8).
    """
    from .models import CardDesign

    now = timezone.now()
    pending = servable_queryset(
        CardDesign.objects.filter(pk=design_id, domain="event_card", event__isnull=False,
                                  archived_at__isnull=True, event_reconcile_due_at__lte=now),
        relation="makerspace",
    )
    scope = pending.values_list("makerspace_id", "event_id").first()
    if scope is None:
        return
    from apps.events.models_event import Event
    from apps.events.services_core import lock_event_parent

    space_id, event_id = scope
    with tenant_write(space_id):
        tenant_ids = (space_id,)
        enter_pii_fence(tenant_ids)
        lock_makerspaces(tenant_ids, role="write", serialize=True, for_pii=True)
        event = Event.objects.filter(pk=event_id, makerspace_id=space_id).first()
        if event is None or lock_event_parent(event).first() is None:
            return
        design = lock_domain_parent(tenant_ids, pending.filter(event_id=event_id), role="write", skip_locked=True).first()
        if design is None:
            return
        try:
            with transaction.atomic():
                from apps.events.id_cards import reconcile_event
                reconcile_event(design.event_id)
        except Exception:
            logger.exception("event_card_issue_after_publish_failed", extra={"design_id": design_id})
            design.event_reconcile_due_at = now + timedelta(minutes=15)
            audit.record(None, "card_design.event_reconcile_failed", makerspace=design.makerspace, target=design,
                         meta={"design_id": design.pk, "event_id": design.event_id})
        else:
            design.event_reconcile_due_at = None
        design.save(update_fields=["event_reconcile_due_at"])


@safe_notification
def photo_requested(request_id, reminder=False):
    from .models import CardPhotoRequest
    from .holders import registered
    row = CardPhotoRequest.objects.filter(pk=request_id).first()
    if row is None or row.resolved_at:
        return None
    spec = registered().get(row.holder_kind)
    card = spec.model().objects.filter(pk=row.holder_id).first() if spec else None
    if card is None or not spec.account_id(card):
        return None
    from apps.accounts.models import User
    def copy():
        text = (gettext("Reminder: please add a new photo for your card.") if reminder else
                gettext("Please add a new photo for your card. Your card stays valid meanwhile."))
        if row.reason:
            text += " " + gettext("Note from the staff: %(note)s") % {"note": row.reason}
        return body(gettext("Your card needs a new photo"), text, _member_link(card.makerspace))
    return fanout(row=row, space=card.makerspace, feature=FEATURE[row.holder_kind], stream="membership",
                  event="card_photo_requested", source_kind=PHOTO_SOURCE,
                  revision=revision(row.pk, "reminder" if reminder else "request"),
                  owner=User.objects.get(pk=spec.account_id(card)),
                  owner_body=copy, staff=False)


@safe_notification
def job_finished(job_id):
    from .models import CardJob
    job = CardJob.objects.select_related("makerspace", "requested_by").filter(pk=job_id).first()
    if job is None or job.requested_by is None or job.kind not in ("bulk_sheet", "bulk_per_person", "zip", "email"):
        return None
    def copy():
        text = {"succeeded": lambda: gettext("Your card job has finished. The file is ready for 7 days."),
                "failed": lambda: gettext("Your card job could not finish. Try again or narrow the selection."),
                "cancelled": lambda: gettext("Your card job was cancelled.")}.get(
            job.state, lambda: gettext("Your card job changed."))()
        if job.kind == "email" and job.state == "succeeded":
            text = gettext("Card email job finished. Queued {sent}. Failed {failed}, including {capped} over the limit.").format(
                sent=job.done, failed=job.failed, capped=job.params.get("capped", 0),
            )
        return body(gettext("Card job %(state)s") % {"state": job.get_state_display().lower()}, text,
                    staff_link(job.makerspace, "member-cards"))
    return fanout(row=job, space=job.makerspace, feature="members", stream="membership", event="card_job_finished",
                  source_kind=JOB_SOURCE, revision=revision(job.pk, job.state), owner=job.requested_by,
                  owner_body=copy, staff=False)


def _eligible_card(envelope):
    from .holders import registered
    kind = (envelope.context or {}).get("holder_kind")
    spec = registered().get(kind)
    card = spec.model().objects.filter(pk=envelope.source_id, makerspace_id=envelope.makerspace_id).first() if spec else None
    if (envelope.context or {}).get("removed"):  # a deleted request (d15 S3): true while it stays deleted
        return spec is not None and card is None
    if not card or spec.account_id(card) != envelope.recipient_id:
        return False
    standing = spec.standing(card)
    if envelope.event == "programme_card_decided":  # also the answer "no": a rejected card has no standing (R2)
        return standing is not None or card.status == "rejected"
    return standing not in (None, "revoked")  # "your card is ready" is not said of a revoked one


def _eligible_design(envelope):
    from .models import CardDesignApproval
    rows = CardDesignApproval.objects.filter(pk=envelope.source_id, design__makerspace_id=envelope.makerspace_id)
    if envelope.event == "card_design_withdrawn":
        return rows.filter(decision="withdrawn", requested_by_id=envelope.recipient_id).exists()
    return rows.filter(decision="pending").exists()


def _eligible_photo(envelope):
    from .models import CardPhotoRequest
    return CardPhotoRequest.objects.filter(pk=envelope.source_id, makerspace_id=envelope.makerspace_id,
                                           resolved_at__isnull=True).exists()


def _eligible_job(envelope):
    from .models import CardJob
    return CardJob.objects.filter(pk=envelope.source_id, makerspace_id=envelope.makerspace_id,
                                  requested_by_id=envelope.recipient_id).exists()


def register():
    register_source(CARD_SOURCE, NotificationSource(_eligible_card))
    register_source(DESIGN_SOURCE, NotificationSource(_eligible_design))
    register_source(PHOTO_SOURCE, NotificationSource(_eligible_photo))
    register_source(JOB_SOURCE, NotificationSource(_eligible_job))

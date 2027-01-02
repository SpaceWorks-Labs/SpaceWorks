"""Tell a card holder, or an applicant, about a change to a programme card (d15 S1, S3, review R1).

The text is neutral and gives no reason: reasons stay private to staff. An account gets the inbox notice of a card
decision; somebody without one gets a mail when an address is stored.

Nothing is prepared in the request. After the commit the cards go out in batches of ``BATCH``: one job per batch where
a worker or the free profile's tick runs them (only ids travel in a job). Without a broker (eager Celery) a batch runs
in the request, after the commit, so the change can no longer time out and roll back. A deleted card has no row left
to read, so its mail is handed to the outbox straight after the commit: one stored row per address.
"""
import logging
from functools import partial
from uuid import uuid4

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext

from apps.integrations.notification_links import local_link
from apps.integrations.notification_outbox import emit
from apps.operations.notifications_p2 import body, revision, safe_notification

logger = logging.getLogger(__name__)
EVENT = "programme_card_decided"
BATCH = 200


def waits(card):
    """Somebody still waits for this card: they asked, hold an account, or were sent an invite."""
    from .models import IdProgrammeCard
    return card.status == "pending" and bool(
        card.user_id or card.source == IdProgrammeCard.Source.FORM or card.invite_digest)


def tell(space, cards, *, removed=False):
    """Call inside the change, while the cards still exist. ``removed``: the request itself is being deleted."""
    marker = timezone.now().isoformat()  # one change, one notice; the same card can be revoked again later
    linked = [[card.pk, card.user_id] for card in cards if card.user_id]
    _later(tell_accounts, space, linked, marker, removed)
    others = [card for card in cards if not card.user_id and card.email]
    if not removed:
        _later(mail_cards, space, [card.pk for card in others], False)
    elif others:
        transaction.on_commit(partial(mail_holders, space, [card.email for card in others], True), robust=True)


def tell_decided(space, cards, marker):
    """Approve or reject: an account has the card decision notice, a person without one gets the request mail."""
    _later(decided_accounts, space, [card.pk for card in cards if card.user_id], marker)
    _later(mail_cards, space, [card.pk for card in cards if not card.user_id and card.email], True)


def _later(job, space, items, *rest):
    if items:
        transaction.on_commit(partial(_in_batches, job, space, items, rest), robust=True)


def _in_batches(job, space, items, rest):
    from apps.integrations.fanout_jobs import enqueue_job
    from apps.integrations.mail_providers.budget_config import free_profile

    for start in range(0, len(items), BATCH):
        args = (space, items[start:start + BATCH], *rest)
        if free_profile():  # no worker: the tick runs the stored job, the request only writes it
            enqueue_job(space, f"{job.__module__}.{job.__qualname__}", args, {}, feature="members", event=EVENT,
                        key=uuid4().hex)
        else:
            job(*args)


def _each(function, items):
    """One failing card must not silence the rest of its batch."""
    for item in items:
        try:
            with transaction.atomic():
                function(item)
        except Exception as exc:  # noqa: BLE001 - logged, the other holders are still told
            logger.warning("card_holder_notice_failed", extra={"failure_type": type(exc).__name__})


def _words(space, removed, *, account):
    """A deleted or undecided request is no longer (or not yet) under My cards, so it points to the staff."""
    news = (gettext("There is news about your ID card request.") if removed
            else gettext("There is news about your ID card."))
    where = (gettext("Open My cards for details.") if account and not removed
             else gettext("Ask the staff at %(space)s for details.") % {"space": space.name})
    return gettext("%(space)s: your card") % {"space": space.name}, f"{news} {where}"


@safe_notification
def tell_accounts(space, linked, marker, removed):
    from apps.accounts.models import User

    owners = User.objects.in_bulk([owner for _, owner in linked])
    link = local_link(space, "member", "cards")
    from apps.card_designs.notifications import CARD_SOURCE

    def one(pair):
        card_id, owner_id = pair
        owner = owners.get(owner_id)
        if owner is not None:
            emit(makerspace=space, recipient=owner, feature="members", stream="membership", event=EVENT,
                 audience="requester", source_kind=CARD_SOURCE, source_id=card_id,
                 revision=revision("holder", card_id, marker), dedup_key=f"idcard:{card_id}:{marker}:{owner_id}",
                 context={"card_id": card_id, "holder_kind": "programme_card", "removed": removed},
                 rendered=lambda: body(*_words(space, removed, account=True), link))

    _each(one, linked)


@safe_notification
def decided_accounts(space, card_ids, marker):
    from apps.card_designs.notifications import programme_decided

    _each(lambda card_id: programme_decided(card_id, marker), card_ids)


@safe_notification
def mail_cards(space, card_ids, request):
    from .models import IdProgrammeCard

    rows = IdProgrammeCard.objects.filter(makerspace_id=space.pk, pk__in=card_ids).order_by("pk")
    mail_holders(space, [card.email for card in rows if not card.user_id and card.email], request)


def mail_holders(space, addresses, removed):
    from apps.card_designs.switches import programmes_on
    from apps.integrations.dispatch_outbox import dispatch_email
    from apps.makerspaces.servability import is_servable
    from config.locale_resolution import override_for

    if not is_servable(space) or not programmes_on(space):
        return
    with override_for(makerspace=space):
        subject, text = _words(space, removed, account=False)
    _each(lambda email: dispatch_email(to_email=email, subject=subject, text_body=text, makerspace=space,
                                       stream="membership", event=EVENT, audience="requester", feature="members"),
          addresses)

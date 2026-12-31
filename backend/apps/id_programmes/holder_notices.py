"""Tell a card holder, or an applicant, about a change that the approve and reject notice does not cover (d15 S1, S3).

The text is neutral and gives no reason: reasons stay private to staff. An account gets the inbox notice of a card
decision; somebody without one gets a mail when an address is stored. Only ids travel in the notice job.
"""
from functools import partial

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext

from apps.integrations.notification_links import local_link
from apps.integrations.notification_outbox import emit
from apps.operations.notifications_p2 import body, revision, safe_notification

EVENT = "programme_card_decided"


def tell(space, cards, *, removed=False):
    """Call inside the change, while the cards still exist. ``removed``: the request itself is being deleted."""
    marker = timezone.now().isoformat()  # one change, one notice; the same card can be revoked again later
    linked = [(card.pk, card.user_id) for card in cards if card.user_id]
    if linked:
        tell_accounts(space.pk, linked, marker, removed)
    _mail_after_commit(space, cards, removed)


def mail_request(space, cards):
    """Approve or reject: an account has the card decision notice, a person without one gets this mail."""
    _mail_after_commit(space, cards, True)


def _mail_after_commit(space, cards, request):
    mails = [(card.pk, card.email) for card in cards if not card.user_id and card.email]
    if mails:
        transaction.on_commit(partial(mail_holders, space, mails, request), robust=True)


def _words(space, removed, *, account):
    """A deleted request is no longer under My cards, so it always points to the staff."""
    news = (gettext("There is news about your ID card request.") if removed
            else gettext("There is news about your ID card."))
    where = (gettext("Open My cards for details.") if account and not removed
             else gettext("Ask the staff at %(space)s for details.") % {"space": space.name})
    return gettext("%(space)s: your card") % {"space": space.name}, f"{news} {where}"


@safe_notification
def tell_accounts(makerspace_id, linked, marker, removed):
    from apps.accounts.models import User
    from apps.card_designs.notifications import CARD_SOURCE
    from apps.makerspaces.models import Makerspace

    space = Makerspace.objects.get(pk=makerspace_id)
    owners = User.objects.in_bulk([owner for _, owner in linked])
    link = local_link(space, "member", "cards")
    for card_id, owner_id in linked:
        owner = owners.get(owner_id)
        if owner is None:
            continue
        emit(makerspace=space, recipient=owner, feature="members", stream="membership", event=EVENT,
             audience="requester", source_kind=CARD_SOURCE, source_id=card_id,
             revision=revision("holder", card_id, marker), dedup_key=f"idcard:{card_id}:{marker}:{owner_id}",
             context={"card_id": card_id, "holder_kind": "programme_card", "removed": removed},
             rendered=lambda: body(*_words(space, removed, account=True), link))


def mail_holders(space, mails, removed):
    from apps.card_designs.switches import programmes_on
    from apps.integrations.dispatch_outbox import dispatch_email
    from apps.makerspaces.servability import is_servable
    from config.locale_resolution import override_for

    if not is_servable(space) or not programmes_on(space):
        return
    with override_for(makerspace=space):
        subject, text = _words(space, removed, account=False)
    for _card_id, email in mails:
        dispatch_email(to_email=email, subject=subject, text_body=text, makerspace=space, stream="membership",
                       event=EVENT, audience="requester", feature="members")

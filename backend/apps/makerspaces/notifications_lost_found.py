"""Tell a member that their claim on a lost property item was declined (d15 F4), or that the item left the board.

The text names no detail of the item: the same words could otherwise help somebody make a false claim.
"""
from django.utils.translation import gettext

from apps.accounts import rbac
from apps.hardware_requests.notifications_p2 import fanout, revision
from apps.integrations.notification_links import local_link
from apps.integrations.notification_sources import NotificationSource, register_source
from apps.operations.notifications_p2 import safe_notification

KIND = "members.lost_found"
EVENT = "lost_found_claim_declined"


@safe_notification
def notify_declined_claim(item, claimant, marker):
    space = item.makerspace
    own = lambda: {  # noqa: E731 - built in the claimant's language by emit()
        "subject": gettext("Your lost property claim at %(space)s") % {"space": space.name},
        "text": gettext("The staff at %(space)s could not accept your claim on a lost property item. If you think "
                        "this is a mistake, please talk to them.") % {"space": space.name},
        "link": local_link(space, "member")}
    return fanout(space=space, feature="members", stream="membership", event=EVENT, kind=KIND, source=item.pk,
                  version=revision(item.pk, claimant.pk, marker), subject=item, owner=claimant, own=own, staff=None,
                  context={"claimant_id": claimant.pk})


@safe_notification
def notify_closed_claim(item, claimant, marker):
    """Staff handed the item to somebody else or disposed of it: neither is said, nor anything about the item."""
    space = item.makerspace
    own = lambda: {  # noqa: E731 - built in the claimant's language by emit()
        "subject": gettext("Your lost property claim at %(space)s") % {"space": space.name},
        "text": gettext("The lost property item you asked for at %(space)s is no longer on the board, so your claim "
                        "is closed. If you have questions, talk to the staff.") % {"space": space.name},
        "link": local_link(space, "member")}
    return fanout(space=space, feature="members", stream="membership", event=EVENT, kind=KIND, source=item.pk,
                  version=revision(item.pk, claimant.pk, "closed", marker), subject=item, owner=claimant, own=own,
                  staff=None, context={"claimant_id": claimant.pk, "closed": True})


def eligible(envelope):
    from apps.makerspaces.servability import is_servable

    from .lost_found_services import board_on
    from .models_lost_found import LostFoundItem
    item = rbac.scope_notification_policy(LostFoundItem.objects.all(),
        makerspace_id=envelope.makerspace_id).select_related("makerspace").filter(pk=envelope.source_id).first()
    if not (item and envelope.audience == "requester"
            and envelope.context.get("claimant_id") == envelope.recipient_id
            and envelope.recipient_id != item.claimed_by_id  # handed the item after all: out of date
            and is_servable(item.makerspace) and board_on(item.makerspace)):
        return False
    if envelope.context.get("closed"):  # the request stays on the closed item
        return item.status != LostFoundItem.Status.FOUND
    return envelope.recipient_id != item.claim_requested_by_id  # asked again: out of date


def register():
    register_source(KIND, NotificationSource(eligible))

"""The few messages that are e-mailed although their family's e-mail box is off by default (decision 2430).

A space that has chosen nothing would otherwise tell a person nothing about their own money, claim or ID card. Two
things are a choice of the space: a stored box for that family, on or off, and an e-mail channel stored as disabled. An
enabled channel (its own sender, say) changes nothing here. Everything else still counts: the `email` module, the
recipient selection, the person's own choice, the account and a proven address.
"""
from apps.accounts import rbac
from apps.integrations.models import NotificationPreference
from apps.integrations.models_endpoints import ChannelConfiguration

from .after_leaving import KEEPS

FEATURES = ("payments", "members", "events")  # the families the listed messages belong to


def listed(envelope):
    key = (envelope.source_kind, envelope.event)
    if envelope.audience == "staff":  # two queues only: money paid out twice, and a travel step given up
        if key == ("payments.l5", "refund_needs_check"):
            return bool(envelope.context.get("duplicate"))
        return (key == ("event.reimbursement.queue", "reimbursement.queue")
                and envelope.context.get("kind") == "deadline_failed")
    return key in KEEPS or key == ("card_designs.card_notice", "programme_card_decided")


def unchosen(space, features):
    """Those of ``features`` whose e-mail the space has neither boxed nor switched off."""
    def rows(model):
        return rbac.scope_notification_policy(model.objects.all(), makerspace_id=space.pk)

    channel = rows(ChannelConfiguration).filter(channel="email").first()
    if channel is not None and not (channel.enabled and channel.personal_enabled):
        return []
    stored = set(rows(NotificationPreference).filter(channel="email").values_list("feature", flat=True))
    return [feature for feature in features if feature not in stored]


def on_by_default(envelope):
    return listed(envelope) and bool(unchosen(envelope.makerspace, (envelope.feature,)))

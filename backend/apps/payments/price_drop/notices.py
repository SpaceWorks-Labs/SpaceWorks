"""Tell a member that staff recorded money owed to them as dealt with (d15 S2).

It says what is recorded, not that anything was paid: the record holds no payment.
"""
from django.utils.translation import gettext

from apps.integrations.notification_links import payment_link
from apps.integrations.notification_sources import NotificationSource, register_source
from apps.operations.notifications_p2 import body, fanout, revision, safe_notification, scoped

SOURCE = "payments.price_drop"
EVENT = "price_drop_settled"


@safe_notification
def notify_settled(payment, marker, amount, currency):
    if payment.member_id is None:
        return None
    space = payment.makerspace
    own = lambda: body(  # noqa: E731 - built in the member's language by emit()
        gettext("Money owed to you at %(space)s") % {"space": space.name},
        gettext("The staff at %(space)s recorded that %(amount)s %(currency)s owed to you has been dealt with. If you "
                "have not received it, please talk to them.")
        % {"space": space.name, "amount": amount, "currency": currency},
        payment_link(space))
    return fanout(row=payment, space=space, feature="payments", stream="payments", event=EVENT, source_kind=SOURCE,
                  revision=revision("price_drop", payment.pk, marker), owner=payment.member, owner_body=own,
                  staff=False, rooms=False, context={"payment_id": payment.pk})


def eligible(envelope):
    from apps.makerspaces.servability import is_servable

    from ..models import Payment
    payment = scoped(Payment, envelope.makerspace_id).select_related("makerspace").filter(
        pk=envelope.context.get("payment_id")).first()
    return bool(payment and envelope.audience == "requester" and payment.member_id == envelope.recipient_id
                and is_servable(payment.makerspace))


def register():
    register_source(SOURCE, NotificationSource(eligible))

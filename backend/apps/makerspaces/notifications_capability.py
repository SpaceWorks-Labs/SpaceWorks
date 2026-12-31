"""Tell a member that "can refer" or "can verify" was given to them or taken away (d15 S4). Personal only."""
from django.utils import timezone
from django.utils.translation import gettext

from apps.accounts import rbac
from apps.hardware_requests.notifications_p2 import fanout, revision
from apps.integrations.notification_links import local_link
from apps.integrations.notification_sources import NotificationSource, register_source
from apps.operations.notifications_p2 import safe_notification

from .models import MakerspaceMembership

KIND = "members.capability"
EVENT = "member_capability_changed"


def _sentence(field, value, space):
    texts = {
        ("can_refer", True): gettext("You can now refer new members to %(space)s."),
        ("can_refer", False): gettext("You can no longer refer new members to %(space)s."),
        ("can_verify", True): gettext("You can now verify members at %(space)s."),
        ("can_verify", False): gettext("You can no longer verify members at %(space)s."),
    }
    return texts[(field, value)] % {"space": space.name}


def tell_changed(membership, field):
    """Call inside the change, only when the value really moved."""
    notify_changed(membership, field, bool(getattr(membership, field)), timezone.now().isoformat())


@safe_notification
def notify_changed(membership, field, value, marker):
    space = membership.makerspace
    own = lambda: {  # noqa: E731 - built in the member's language by emit()
        "subject": gettext("Your membership at %(space)s changed") % {"space": space.name},
        "text": _sentence(field, value, space), "link": local_link(space, "member")}
    return fanout(space=space, feature="members", stream="membership", event=EVENT, kind=KIND, source=membership.pk,
                  version=revision(membership.pk, field, marker), subject=membership, owner=membership.user, own=own,
                  staff=None, context={"field": field, "value": value})


def eligible(envelope):
    from apps.makerspaces.platform import module_enabled
    from apps.makerspaces.servability import is_servable

    row = rbac.scope_notification_policy(MakerspaceMembership.objects.all(),
        makerspace_id=envelope.makerspace_id).select_related("makerspace").filter(pk=envelope.source_id).first()
    field = (envelope.context or {}).get("field")
    return bool(row and envelope.audience == "requester" and row.user_id == envelope.recipient_id
                and field in ("can_refer", "can_verify")
                and getattr(row, field) == envelope.context.get("value")  # changed back: out of date
                and is_servable(row.makerspace) and module_enabled(row.makerspace, "membership"))


def register():
    register_source(KIND, NotificationSource(eligible))

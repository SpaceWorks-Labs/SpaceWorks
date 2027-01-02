"""The reminder that a member still owes details (decision 10), as a catalogue notification.

One intent per reminder ROUND (`MemberDetailsReminder.sent_count`), to the member only: it names the space, never a
question or an answer (the member reads those after signing in). The envelope is re-checked at delivery: the
membership must still be active, the switch on, the details still incomplete and the round still the current one.
"""
from django.utils.translation import gettext

from apps.accounts import rbac
from apps.hardware_requests.notifications_p2 import fanout, revision
from apps.integrations.notification_links import local_link
from apps.integrations.notification_sources import NotificationSource, register_source
from apps.makerspaces.constants import MEMBER_ANSWERS_FEATURE

KIND = "members.details_needed"
EVENT = "details_needed"


def _version(reminder):
    """Each round is one fresh ask; a repeat of the same round is a no-op."""
    return revision(reminder.pk, reminder.sent_count)


def notify_needed(reminder):
    space = reminder.makerspace
    own = lambda: {  # noqa: E731 - built in the member's language by emit()
        "subject": gettext("%(space)s needs a few more details from you") % {"space": space.name},
        "text": gettext("%(space)s has added questions to its join form that your membership does not answer yet. "
                        "Sign in and complete your details on your Home page.") % {"space": space.name},
        "link": local_link(space, "member")}
    return fanout(space=space, feature="members", stream="membership", event=EVENT, kind=KIND,
                  source=reminder.pk, version=_version(reminder), subject=reminder,
                  owner=reminder.membership.user, own=own, staff=None, context={})


def eligible(envelope):
    from apps.makerspaces.platform import feature_enabled
    from apps.makerspaces.servability import is_servable
    from apps.member_answers import completeness
    from apps.member_answers.models import MemberDetailsReminder
    reminder = rbac.scope_notification_policy(MemberDetailsReminder.objects.all(),
        makerspace_id=envelope.makerspace_id).select_related("makerspace", "membership__user").filter(
        pk=envelope.source_id).first()
    if (reminder is None or envelope.audience != "requester" or _version(reminder) != envelope.revision
            or reminder.membership.user_id != envelope.recipient_id or reminder.membership.status != "active"
            or not is_servable(reminder.makerspace) or not feature_enabled(reminder.makerspace, MEMBER_ANSWERS_FEATURE)):
        return False
    return bool(completeness.incomplete_ids(reminder.makerspace, [reminder.membership]))


def register():
    from apps.integrations.fanout_jobs import register as register_fanout
    # Deferred jobs written before the reminder began committing with its envelope still resolve here.
    register_fanout(notify_needed)
    register_source(KIND, NotificationSource(eligible))

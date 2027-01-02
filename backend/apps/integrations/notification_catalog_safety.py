"""Safety notifications (lockout/tag-out). Staff alerts through the notifications module's inbox.

`EMIT_SOURCES_SAFETY` maps the `safety.` event prefix to the `machines` module (the map holds module keys only); the
`safety.tagout` capability gate is the tag-out service itself, which refuses and never notifies while it is off. Failing to notify never fails a tag-out: `emit_notification` is fail-safe.
"""
from django.utils.translation import gettext

EMIT_SOURCES_SAFETY = {"safety.": "machines"}


def notify_tagout(machine, event, row):
    from apps.notifications.emit import emit_notification
    space, name = machine.makerspace, machine.name
    if event == "tagged_out":
        emit_notification(space, level="warning", event="safety.tagout_started",
                          title=gettext("%(machine)s is tagged out") % {"machine": name},
                          body=row.reason, url_path="/admin/machines")
    elif event == "released":
        emit_notification(space, level="info", event="safety.tagout_released",
                          title=gettext("%(machine)s is released from tag-out") % {"machine": name},
                          body="", url_path="/admin/machines")

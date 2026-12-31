"""D15: a staff notice reaches the in-app inbox of the people who can act on it, and nobody else.

The web app reads only the inbox, so a feed row alone reaches nobody.
"""
import pytest

from apps.makerspaces.models import Makerspace
from apps.notifications.models_inbox import NotificationInboxRow

pytestmark = pytest.mark.django_db


def readers(space, event):
    return set(NotificationInboxRow.objects.filter(makerspace=space, event=event).values_list("user_id", flat=True))


@pytest.mark.parametrize("event", ["platform.payment_account_changed", "platform.sender_changed"])
def test_a_changed_account_or_sender_reaches_the_space_managers_inbox_only(world, event,
                                                                           django_capture_on_commit_callbacks):
    from apps.integrations.sender_change_notice import tell_spaces
    inventory = world.person("wire-inventory", "inventory_manager")
    with django_capture_on_commit_callbacks(execute=True):
        tell_spaces("payments", None, spaces=Makerspace.objects.filter(pk=world.space.pk), event=event,
                    message=lambda: ("Where payments go has changed", "Asha changed the keys."))
    assert readers(world.space, event) == {world.staff.pk}
    assert inventory.pk not in readers(world.space, event)
    row = NotificationInboxRow.objects.get(makerspace=world.space, event=event)
    assert row.feature == "api_access" and row.link.endswith("/admin/settings")


def test_a_paused_or_taken_over_report_reaches_the_space_managers_inbox_only(world, django_capture_on_commit_callbacks):
    from apps.operations import report_schedule_holders as holders
    from apps.operations.models import ReportSchedule
    inventory = world.person("wire-inventory", "inventory_manager")
    schedule = ReportSchedule.objects.create(makerspace=world.space, report_key="overdue", created_by=inventory,
                                             cadence="weekly", next_run_at=world.booking.starts_at)
    with django_capture_on_commit_callbacks(execute=True):
        holders.tell_managers(schedule, holders.LACKS_ACTION)
        holders.tell_managers(schedule, holders.LACKS_ACTION)  # told once until somebody takes it over
        holders._tell_dropped(schedule, 2)
    for event in ("reports.schedule_paused", "reports.recipients_dropped"):
        assert readers(world.space, event) == {world.staff.pk}
        assert NotificationInboxRow.objects.filter(makerspace=world.space, event=event).count() == 1

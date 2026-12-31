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


@pytest.mark.parametrize("area,subject", [("inventory", "inventory_manager"), ("machines", "machine_manager")])
def test_an_unsent_repair_message_reaches_only_those_who_may_send_it_again(world, area, subject,
                                                                         django_capture_on_commit_callbacks,
                                                                         monkeypatch):
    from types import SimpleNamespace
    from apps.maintenance.repairs import dispatch_sweep
    monkeypatch.setattr("apps.maintenance.repairs.areas.on", lambda *_: True)
    manager = world.person("wire-area-manager", subject)
    outsider = world.person("wire-outsider", "machine_manager" if area == "inventory" else "inventory_manager")
    # The sweep reads only these fields; the real authority rule decides who may act.
    issue = SimpleNamespace(pk=41, area=area, makerspace=world.space, makerspace_id=world.space.pk,
                            subject_type="inventory_product" if area == "inventory" else "machine", subject=None)
    with django_capture_on_commit_callbacks(execute=True):
        dispatch_sweep._tell_not_sent(issue)
    got = readers(world.space, "maintenance.message_not_sent")
    assert {manager.pk, world.staff.pk} <= got
    assert outsider.pk not in got and world.owner.pk not in got


@pytest.mark.parametrize("stage", ["completed", "failed"])
def test_a_finished_restore_reaches_the_space_managers_inbox_once(world, stage, django_capture_on_commit_callbacks):
    from django.utils import timezone
    from apps.backup import space_restore_notifications as restore
    from apps.backup.models import MakerspaceRestoreOperation
    inventory = world.person("wire-inventory", "inventory_manager")
    op = MakerspaceRestoreOperation(pk=1, makerspace=world.space, stage=stage, error_code="", report={},
                                    snapshot_at=timezone.now())
    with django_capture_on_commit_callbacks(execute=True):
        restore.notify_outcome(op)
    event = f"backup.space_restore_{stage}"
    got = NotificationInboxRow.objects.filter(makerspace=world.space, user=world.staff, feature="api_access")
    assert got.filter(event__in=[event, f"space_restore_{stage}"]).count() == 1
    assert not NotificationInboxRow.objects.filter(makerspace=world.space, user=inventory).exists()


@pytest.mark.parametrize("module", ["encryption.key_notifications", "tenant_migration.selfhost_move_notifications"])
def test_rekey_and_move_notices_reach_the_space_managers_inbox_only(world, module, monkeypatch,
                                                                  django_capture_on_commit_callbacks):
    from importlib import import_module
    from types import SimpleNamespace
    notes = import_module(f"apps.{module}")
    monkeypatch.setattr(notes, "content", lambda _: {"subject": "s", "text": "t", "link": "/admin/settings"})
    monkeypatch.setattr(notes, "_email", lambda _: None)
    inventory = world.person("wire-inventory", "inventory_manager")
    row = SimpleNamespace(pk=1, makerspace=world.space, makerspace_id=world.space.pk, status="failed",
                          completed_at=None, updated_at=None)
    with django_capture_on_commit_callbacks(execute=True):
        (notes.notify if hasattr(notes, "notify") else notes.notify_status)(row)
    assert NotificationInboxRow.objects.filter(makerspace=world.space, user=world.staff).count() == 1
    assert not NotificationInboxRow.objects.filter(makerspace=world.space, user=inventory).exists()


def test_a_changed_payment_account_is_mailed_to_the_managers_whatever_they_switched_off(
        world, django_capture_on_commit_callbacks):
    """PostgreSQL. Decision 2425: the actor is a manager too, and gets both."""
    from django.utils import timezone
    from apps.integrations.delivery_sources import prepare
    from apps.integrations.models_email import EmailLog
    from apps.makerspaces.models import MakerspaceMembership
    from apps.payments import account_change_notice
    world.staff.email_verified_at = timezone.now()
    world.staff.save(update_fields=["email_verified_at"])
    MakerspaceMembership.staff_tracks.filter(user=world.staff).update(receives_notifications=False)
    with django_capture_on_commit_callbacks(execute=True):
        account_change_notice.space_account_changed(world.space.pk, world.staff, "razorpay")
    mails = EmailLog.objects.filter(source_kind="payments.account_changed", event="payment_account_changed")
    mine = mails.get(recipient_id=world.staff.pk)
    assert prepare(mine) and "Razorpay" in mine._rendered_email.text_body
    assert world.staff.pk in readers(world.space, "platform.payment_account_changed")
    assert world.other.pk not in readers(world.space, "platform.payment_account_changed")
    assert not mails.filter(recipient_id=world.other.pk).exists()


def test_a_new_upi_id_is_mailed_to_every_manager(world, django_capture_on_commit_callbacks):
    """PostgreSQL. Decision 2425: the space's own payment details warn like a provider account."""
    from django.urls import reverse
    from django.utils import timezone
    from apps.integrations.models_email import EmailLog
    second = world.person("wire-second", "space_manager", verified=True)
    world.staff.email_verified_at = timezone.now()
    world.staff.save(update_fields=["email_verified_at"])
    with django_capture_on_commit_callbacks(execute=True):
        response = world.client(world.staff).patch(
            reverse("payment-billing-settings", args=[world.space.pk]), {"upi_vpa": "lab@okbank"}, format="json")
    assert response.status_code == 200, response.data
    mails = EmailLog.objects.filter(source_kind="payments.account_changed")
    assert {world.staff.pk, second.pk} <= set(mails.values_list("recipient_id", flat=True))
    assert not mails.filter(recipient_id=world.other.pk).exists()

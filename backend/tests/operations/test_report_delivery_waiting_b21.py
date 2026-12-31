"""backend-B21 r2 F6: a report mail held back is "waiting", its link is made when it leaves, and its answer is recorded."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.utils import timezone

from apps.integrations.models_email import EmailLog
from apps.integrations.delivery_sources import SOURCES
from apps.operations import report_delivery_mail as mail
from apps.operations import report_schedule_services as services
from apps.operations.models import ReportDelivery, ReportSchedule


def _settle(monkeypatch, statuses, errors=(), *, before="failed", final=True):
    audited = []
    monkeypatch.setattr(EmailLog, "objects", Mock(**{"filter.return_value.values_list.return_value": statuses}))
    monkeypatch.setattr(mail, "record_answer", lambda delivery, actor=None: audited.append(delivery.status))
    monkeypatch.setattr(mail, "lock_delivery", lambda _pk, _space_id: None)
    delivery = SimpleNamespace(pk=3, status=before, error="interrupted", save=Mock(), schedule=SimpleNamespace(makerspace_id=1))
    mail.settle(delivery, list(errors), final=final)
    return delivery.status, delivery.error, audited


@pytest.mark.parametrize("statuses,errors,expected", [
    (["pending", "sent"], [], ("waiting", "", [])),
    (["pending"], ["slack:off"], ("waiting", "slack:off", [])),
    (["sent", "sent"], [], ("sent", "", ["sent"])),
    (["sent", "failed"], ["email:failed"], ("failed", "email:failed", ["failed"])),
    ([], ["email:RuntimeError"], ("failed", "email:RuntimeError", ["failed"])),
])
def test_the_run_says_waiting_until_every_mail_has_an_answer(monkeypatch, statuses, errors, expected):
    assert _settle(monkeypatch, statuses, errors) == expected


@pytest.mark.parametrize("before,statuses,errors,expected", [
    ("waiting", ["sent"], [], ("sent", "", ["sent"])),
    ("waiting", ["skipped"], [], ("failed", "email:skipped", ["failed"])),
    ("failed", ["failed"], ["email:failed"], ("failed", "email:failed", [])),  # one audit row per answer
    ("failed", ["sent"], ["email:failed"], ("sent", "", ["sent"])),  # a later retry that got through
])
def test_a_late_answer_changes_the_row_and_is_audited_once(monkeypatch, before, statuses, errors, expected):
    assert _settle(monkeypatch, statuses, errors, before=before, final=False) == expected


# --- PostgreSQL ---------------------------------------------------------------------------------------

def test_the_outbox_knows_who_makes_the_link_and_records_the_answer():
    """Without this registration no report mail leaves: the outbox drops mail of a source it does not know."""
    source = SOURCES[mail.SOURCE]
    assert (source.prepare, source.finished, source.digestible) == (mail.prepare, mail.finished, False)


@pytest.fixture
def world(db, monkeypatch):
    from tests.return_helpers import make_member, make_product, make_space
    space = make_space("b21-report-mail")
    make_product(space, name="Drill")
    monkeypatch.setattr(services, "store_report_object", lambda *_a: None)
    monkeypatch.setattr("apps.operations.report_delivery_storage.signed_download_url", lambda key, _day: f"https://b.test/{key}")
    monkeypatch.setattr(services, "signed_download_url", lambda *_a: "")
    schedule = ReportSchedule.objects.create(
        makerspace=space, report_key="most-lent", format="csv", cadence="daily", created_by=make_member("b21-rm", space),
        next_run_at=timezone.now(), recipient_emails=["ops@example.test"])
    return space, schedule


@pytest.mark.django_db
def test_a_mail_held_for_quiet_hours_is_waiting_and_gets_a_fresh_link_when_it_leaves(world, monkeypatch):
    from django.core import mail as outbox
    from apps.audit.models import AuditLog
    from apps.integrations.dispatch import _deliver
    from apps.operations.report_delivery_retention import sweep_report_files
    _space, schedule = world
    morning = timezone.now() + timedelta(hours=9)
    monkeypatch.setattr("apps.integrations.timing_dispatch.quiet_until", lambda *_a: morning)
    counts = {"delivered": 0, "failed": 0, "skipped": 0}
    delivery = services.run_schedule(schedule.pk, force=True, counts=counts)
    log = EmailLog.objects.get(source_kind=mail.SOURCE, source_id=delivery.pk)
    assert (delivery.status, log.status, counts) == ("waiting", "pending", {"delivered": 0, "failed": 0, "skipped": 0, "waiting": 1})
    assert "https://" not in log.text_body
    assert not AuditLog.objects.filter(action="report_schedule.delivered").exists()

    ReportDelivery.objects.filter(pk=delivery.pk).update(expires_at=timezone.now() - timedelta(hours=1))
    sweep_report_files(timezone.now(), delete_object=Mock(side_effect=AssertionError("deleted a file still to be sent")))
    monkeypatch.setattr("apps.integrations.timing_dispatch.quiet_until", lambda *_a: None)
    _deliver(EmailLog.objects.get(pk=log.pk))
    delivery.refresh_from_db()
    assert delivery.status == "sent" and delivery.expires_at > timezone.now()
    assert f"https://b.test/{delivery.object_key}" in outbox.outbox[-1].body
    assert AuditLog.objects.filter(action="report_schedule.delivered", meta__delivery_id=delivery.pk).count() == 1


@pytest.mark.django_db
def test_a_held_mail_is_not_sent_to_an_address_taken_off_the_schedule(world, monkeypatch):
    from apps.integrations.dispatch import _deliver
    _space, schedule = world
    monkeypatch.setattr("apps.integrations.timing_dispatch.quiet_until", lambda *_a: timezone.now() + timedelta(hours=9))
    delivery = services.run_schedule(schedule.pk, force=True)
    ReportSchedule.objects.filter(pk=schedule.pk).update(recipient_emails=["other@example.test"])
    monkeypatch.setattr("apps.integrations.timing_dispatch.quiet_until", lambda *_a: None)
    _deliver(EmailLog.objects.get(source_kind=mail.SOURCE, source_id=delivery.pk))
    delivery.refresh_from_db()
    assert (delivery.status, delivery.error) == ("failed", "email:skipped")


@pytest.mark.django_db
def test_a_mail_without_an_answer_for_a_week_is_given_up_with_its_file(world, monkeypatch):
    from apps.operations.report_delivery_retention import sweep_report_files
    _space, schedule = world
    now = timezone.now()
    row = ReportDelivery.objects.create(schedule=schedule, object_key="reports/x/most-lent/a.csv", status="waiting", expires_at=now)
    ReportDelivery.objects.filter(pk=row.pk).update(created_at=now - timedelta(days=8))
    sweep_report_files(now, delete_object=lambda _key: True)
    row.refresh_from_db()
    assert (row.status, row.error, row.object_key) == ("failed", "email:not_sent", "")
